"""Port of dev 8995600d4, 1a49918cc and 86f0036b3: the support redaction (src/common/utils/support_common.py) stays linear on a hostile line,
redacts JSON ModSecurity audit bodies and masks URL credentials in the exported settings."""

import json
from time import process_time

import pytest

from support_common import REDACTED, Anonymizer, mask_config  # type: ignore  (src/common/utils on the path via tests/unit/conftest.py)


def cpu_time(function, text):
    start = process_time()
    function(text)
    return process_time() - start


def assert_grows_linearly(function, make_text, label, size=8000, attempts=12):
    """A line four times longer costs ~4x when linear and ~16x when quadratic, so 8x separates the two with room for noise on both sides.

    CPU time, not wall time, and the least of several runs for each size: a paused process or a busy neighbour only ever adds to a run. The runs repeat
    until the least times satisfy the bound, so a noisy start cannot fail a linear function, while a quadratic one never satisfies it."""
    small_text, large_text = make_text(size), make_text(size * 4)
    small = large = float("inf")
    for _ in range(attempts):
        small = min(small, cpu_time(function, small_text))
        large = min(large, cpu_time(function, large_text))
        if large / max(small, 1e-4) < 8.0:
            return
    pytest.fail(f"{label}: {small:.4f}s -> {large:.4f}s for a line four times longer")


# Every shape found to cost quadratic time before the port: a hostile line of this shape stalled the support archive
SHAPES = {
    "letters": lambda n: "a" * n,
    "dotted letters": lambda n: "a." * (n // 2),
    "scheme without userinfo": lambda n: "http://" + "a" * n,
    "repeated scheme": lambda n: "http://" * (n // 7),
    "userinfo then repeated scheme": lambda n: "http://u:p@h " + "http://" * (n // 7),
    "repeated secret keyword": lambda n: "token" * (n // 5),
    "repeated encoded octet": lambda n: "%41" * (n // 3),
    "unclosed quote": lambda n: 'password="' + "a" * n,
    "unclosed json pair": lambda n: '"token": "' + "a" * n,
    "bearer": lambda n: "bearer " + "a" * n,
}


@pytest.mark.parametrize("name", sorted(SHAPES))
def test_redaction_time_grows_linearly(name):
    assert_grows_linearly(Anonymizer(anonymize=False).redact, SHAPES[name], name)


def test_the_timing_check_fails_on_quadratic_work():
    def quadratic(text):
        for _ in text:
            for _ in text:
                pass

    with pytest.raises(pytest.fail.Exception):
        assert_grows_linearly(quadratic, SHAPES["letters"], "quadratic", size=400, attempts=2)


@pytest.mark.parametrize(
    "text",
    (
        "fetching https://user:s3cr3t@host.example/x.zip now",
        "fetching 1http://user:s3cr3t@host.example/x.zip now",
        "fetching git+ssh://user:s3cr3t@host.example/x.git now",
        "fetching " + "a" * 5000 + "://user:s3cr3t@host.example",
        "fetching http://" * 50 + "http://user:s3cr3t@host.example",
        "x@y http://user:s3cr3t@host.example",
    ),
)
def test_credentials_in_uri_userinfo_still_redacted(text):
    redacted = Anonymizer(anonymize=False).redact(text)
    assert "s3cr3t" not in redacted
    assert f"{REDACTED}@host.example" in redacted


@pytest.mark.parametrize(
    "text, leak",
    (
        ("%%70assword=SECRETVALUE2", "SECRETVALUE2"),
        ("a%70assword: SECRETVALUE3", "SECRETVALUE3"),
        ('{"pass%77ord": "SECRETVALUE4"}', "SECRETVALUE4"),
        ("+%70assword=SECRETVALUE5", "SECRETVALUE5"),
        # a literal "%" before an octet must not turn the octet into another one when the key is decoded again
        ("/.%%41authorization: SECRETVALUE6", "SECRETVALUE6"),
    ),
)
def test_percent_encoded_keys_still_redacted(text, leak):
    assert leak not in Anonymizer(anonymize=False).redact(text)


@pytest.mark.parametrize(
    "text, leak",
    (
        ("my.api-token = SECRETVALUE1", "SECRETVALUE1"),
        ("x_PASSWORD_y:SECRETVALUE2", "SECRETVALUE2"),
        ('"client_secret":"SECRETVALUE3"', "SECRETVALUE3"),
        ("db.password:\n  - SECRETVALUE4\n", "SECRETVALUE4"),
        ("some_key: |\n  SECRETVALUE5\n", "SECRETVALUE5"),
        ("Authorization: Bearer SECRETVALUE6", "SECRETVALUE6"),
    ),
)
def test_keyword_keys_still_redacted(text, leak):
    assert leak not in Anonymizer(anonymize=False).redact(text)


class TestJsonAuditLogBodies:
    """A JSON audit record holds the request body as an escaped JSON string."""

    @staticmethod
    def audit_line(body):
        record = {
            "transaction": {
                "client_ip": "192.0.2.10",
                "request": {"request_line": "POST /login HTTP/1.1", "headers": {"Host": "app.example", "Content-Type": "application/json"}, "body": body},
                "response": {"http_code": 403},
            }
        }
        return json.dumps(record, separators=(",", ":"))

    def test_json_body_credentials_are_redacted(self):
        body = json.dumps({"user": "bob", "password": "P4ssw0rd-LEAK", "nested": {"token": "T0kenLEAK"}, "list": [{"api_key": "KeyLEAK"}]})
        out = Anonymizer(anonymize=False).redact(self.audit_line(body))
        for leak in ("P4ssw0rd-LEAK", "T0kenLEAK", "KeyLEAK"):
            assert leak not in out
        decoded = json.loads(out)  # still one valid JSON record
        assert decoded["transaction"]["request"]["request_line"] == "POST /login HTTP/1.1"
        assert "bob" in out

    def test_double_encoded_body_is_decoded_recursively(self):
        body = json.dumps({"payload": json.dumps({"password": "DeepLEAK"})})
        assert "DeepLEAK" not in Anonymizer(anonymize=False).redact(self.audit_line(body))

    def test_form_body_still_redacted(self):
        assert "FormLEAK" not in Anonymizer(anonymize=False).redact(self.audit_line("user=bob&password=FormLEAK&x=1"))

    def test_unparsable_line_drops_the_body(self):
        line = self.audit_line(json.dumps({"password": "CutLEAK"}))
        broken = line[: line.index("CutLEAK") + 3]  # cut inside the escaped body, no closing quote
        out = Anonymizer(anonymize=False).redact(broken + "\nnext line password=Other1")
        assert "CutLEAK" not in out
        assert "Other1" not in out
        assert "POST /login" in out

    def test_other_lines_are_untouched(self):
        text = "[2026-11-17 10:00:00] - UI - INFO - something happened\n"
        assert Anonymizer(anonymize=False).redact(text) == text

    def test_multiple_lines_each_scrubbed(self):
        lines = [self.audit_line(json.dumps({"password": f"Leak{i}"})) for i in range(3)]
        out = Anonymizer(anonymize=False).redact("\n".join(lines))
        for i in range(3):
            assert f"Leak{i}" not in out
        assert len(out.splitlines()) == 3

    def test_deeply_nested_encoded_body_is_dropped(self):
        body = json.dumps({"password": "NestedLEAK"})
        for _ in range(8):
            body = json.dumps({"payload": body})
        assert "NestedLEAK" not in Anonymizer(anonymize=False).redact(self.audit_line(body))


SETTINGS = {
    "EXTERNAL_PLUGIN_URLS": {"type": "text", "context": "global"},
    "REVERSE_PROXY_HOST": {"type": "text", "context": "multisite"},
    "REVERSE_PROXY_HEADERS": {"type": "text", "context": "multisite"},
    "DATABASE_URI": {"type": "text", "context": "global"},
    "USE_ANTIBOT": {"type": "select", "context": "multisite"},
}


def entry(value, default=""):
    return {"value": value, "global": True, "method": "ui", "default": default, "template": None}


class TestMaskConfigUrls:
    """Credentials in URLs of non-secret settings."""

    @staticmethod
    def mask(**values):
        return mask_config({key: entry(value) for key, value in values.items()}, SETTINGS)

    def test_userinfo_in_url_list_is_masked(self):
        value = self.mask(EXTERNAL_PLUGIN_URLS="https://dl:FT7_SECRET@plugins.example/p.zip https://plain.example/q.zip")["EXTERNAL_PLUGIN_URLS"]["value"]
        assert "FT7_SECRET" not in value
        assert "https://plain.example/q.zip" in value
        assert "@plugins.example/p.zip" in value

    def test_token_only_userinfo_is_masked(self):
        value = self.mask(REVERSE_PROXY_HOST="https://ghp_TOKENLEAK@backend.example:8080")["REVERSE_PROXY_HOST"]["value"]
        assert "TOKENLEAK" not in value

    def test_query_parameters_are_masked(self):
        value = self.mask(EXTERNAL_PLUGIN_URLS="https://h.example/p.zip?version=2&token=QLEAK&api_key=KLEAK&Password=PLEAK#frag")["EXTERNAL_PLUGIN_URLS"][
            "value"
        ]
        for leak in ("QLEAK", "KLEAK", "PLEAK"):
            assert leak not in value
        assert "version=2" in value
        assert value.endswith("#frag")

    def test_default_is_masked_too(self):
        config = {"EXTERNAL_PLUGIN_URLS": entry("", default="https://dl:DEFLEAK@h.example/p.zip")}
        assert "DEFLEAK" not in mask_config(config, SETTINGS)["EXTERNAL_PLUGIN_URLS"]["default"]

    def test_database_uri_query_password_is_masked_and_username_kept(self):
        value = self.mask(DATABASE_URI="postgresql://db-user@db.example/bunkerweb?sslmode=require&password=QUERYLEAK")["DATABASE_URI"]["value"]
        assert "QUERYLEAK" not in value
        assert "db-user@db.example" in value
        value = self.mask(DATABASE_URI="mariadb+pymysql://bunkerweb:s3cr@t!@db:3306/db")["DATABASE_URI"]["value"]
        assert value == f"mariadb+pymysql://bunkerweb:{REDACTED}@db:3306/db"

    def test_header_setting_url_is_masked(self):
        value = self.mask(REVERSE_PROXY_HEADERS="X-Forwarded-For https://u:HDRLEAK@h.example/x;X-Api-Key abc")["REVERSE_PROXY_HEADERS"]["value"]
        assert "HDRLEAK" not in value

    def test_plain_values_unchanged(self):
        config = self.mask(REVERSE_PROXY_HOST="http://backend:8080/path?a=1&b=2", USE_ANTIBOT="captcha")
        assert config["REVERSE_PROXY_HOST"]["value"] == "http://backend:8080/path?a=1&b=2"
        assert config["USE_ANTIBOT"]["value"] == "captcha"

    def test_masking_a_long_url_value_is_linear(self):
        def run(text):
            mask_config({"EXTERNAL_PLUGIN_URLS": entry(text)}, SETTINGS)

        assert_grows_linearly(run, lambda n: "http://" * (n // 7), "mask_config")

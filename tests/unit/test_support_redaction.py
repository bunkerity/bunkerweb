"""Tests for the support redaction shared by the Web UI diagnostics and `bwcli support` (src/common/utils/support_common.py, UI login route)."""

import json
import sys
import unittest
from pathlib import Path
from time import process_time

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO_ROOT / "src/ui"), str(REPO_ROOT / "src/common/utils")]

from support_common import REDACTED, Anonymizer, mask_config  # noqa: E402

SETTINGS = {
    "EXTERNAL_PLUGIN_URLS": {"type": "text", "context": "global"},
    "REVERSE_PROXY_HOST": {"type": "text", "context": "multisite"},
    "REVERSE_PROXY_HEADERS": {"type": "text", "context": "multisite"},
    "DATABASE_URI": {"type": "text", "context": "global"},
    "USE_ANTIBOT": {"type": "select", "context": "multisite"},
}


def entry(value, default=""):
    return {"value": value, "global": True, "method": "ui", "default": default, "template": None}


def scan_time(function, text):
    start = process_time()
    function(text)
    return process_time() - start


class TestRedactorIsLinear(unittest.TestCase):
    """L02-F2: an attacker-sized value must not cost quadratic time in the redactor."""

    SHAPES = {
        "letters": lambda n: "a" * n,
        "dotted letters": lambda n: "a." * (n // 2),
        "scheme without userinfo": lambda n: "http://" + "a" * n,
    }

    def test_scan_time_grows_linearly(self):
        anonymizer = Anonymizer()
        for name, shape in self.SHAPES.items():
            with self.subTest(shape=name):
                # Interleave sizes and measure CPU time so other jobs on the runner don't skew the ratio.
                short_text, long_text = shape(10000), shape(40000)
                small = large = float("inf")
                for _ in range(3):
                    small = min(small, scan_time(anonymizer.redact, short_text))
                    large = min(large, scan_time(anonymizer.redact, long_text))
                # Four times the text costs ~4x when linear, ~16x when quadratic; the absolute bound catches a slow constant factor
                self.assertLess(large / max(small, 1e-6), 8, f"{small:.4f}s -> {large:.4f}s")
                self.assertLess(large, 0.25, f"{large:.4f}s for 40000 characters")

    def test_credentials_in_uri_userinfo_still_redacted(self):
        anonymizer = Anonymizer(anonymize=False)
        for text in (
            "fetching https://user:s3cr3t@host.example/x.zip now",
            "fetching 1http://user:s3cr3t@host.example/x.zip now",
            "fetching git+ssh://user:s3cr3t@host.example/x.git now",
            "fetching " + "a" * 5000 + "://user:s3cr3t@host.example",
        ):
            with self.subTest(text=text[:40]):
                redacted = anonymizer.redact(text)
                self.assertNotIn("s3cr3t", redacted)
                self.assertIn(f"{REDACTED}@host.example", redacted)


class TestLoginUsernameLog(unittest.TestCase):
    """L02-F2: the login route logs a bounded username."""

    def test_long_username_is_bounded_in_the_log_message(self):
        from app.utils import loggable_username

        username = "a" * 64000
        shown = loggable_username(username)
        self.assertLess(len(shown), 200)
        self.assertIn("64000", shown)

    def test_short_username_is_kept_and_control_characters_escaped(self):
        from app.utils import loggable_username

        self.assertEqual(loggable_username("admin"), "'admin'")
        self.assertNotIn("\n", loggable_username("ad\nmin"))

    def test_cut_never_leaves_a_credential_fragment(self):
        from app.utils import loggable_username

        # The cut falls inside the password, but the userinfo was masked first
        username = "https://admin:" + "S3CRETVALUE" * 20 + "@host.example/path"
        shown = loggable_username(username)
        self.assertNotIn("S3CRET", shown)


class TestJsonAuditLogBodies(unittest.TestCase):
    """L08-F2: a JSON audit record holds the request body as an escaped JSON string."""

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
            self.assertNotIn(leak, out)
        decoded = json.loads(out)  # still one valid JSON record
        self.assertEqual(decoded["transaction"]["request"]["request_line"], "POST /login HTTP/1.1")
        self.assertIn("bob", out)

    def test_double_encoded_body_is_decoded_recursively(self):
        inner = json.dumps({"password": "DeepLEAK"})
        body = json.dumps({"payload": inner})
        out = Anonymizer(anonymize=False).redact(self.audit_line(body))
        self.assertNotIn("DeepLEAK", out)

    def test_form_body_still_redacted(self):
        out = Anonymizer(anonymize=False).redact(self.audit_line("user=bob&password=FormLEAK&x=1"))
        self.assertNotIn("FormLEAK", out)

    def test_unparsable_line_drops_the_body(self):
        line = self.audit_line(json.dumps({"password": "CutLEAK"}))
        broken = line[: line.index("CutLEAK") + 3]  # cut inside the escaped body, no closing quote
        out = Anonymizer(anonymize=False).redact(broken + "\nnext line password=Other1")
        self.assertNotIn("CutLEAK", out)
        self.assertNotIn("Other1", out)
        self.assertIn("POST /login", out)

    def test_other_lines_are_untouched(self):
        text = "[2026-11-17 10:00:00] - UI - INFO - something happened\n"
        self.assertEqual(Anonymizer(anonymize=False).redact(text), text)

    def test_multiple_lines_each_scrubbed(self):
        lines = [self.audit_line(json.dumps({"password": f"Leak{i}"})) for i in range(3)]
        out = Anonymizer(anonymize=False).redact("\n".join(lines))
        for i in range(3):
            self.assertNotIn(f"Leak{i}", out)
        self.assertEqual(len(out.splitlines()), 3)


class TestMaskConfigUrls(unittest.TestCase):
    """FT7-F2: credentials in URLs of non-secret settings."""

    def mask(self, **values):
        return mask_config({key: entry(value) for key, value in values.items()}, SETTINGS)

    def test_userinfo_in_url_list_is_masked(self):
        config = self.mask(EXTERNAL_PLUGIN_URLS="https://dl:FT7_SECRET@plugins.example/p.zip https://plain.example/q.zip")
        value = config["EXTERNAL_PLUGIN_URLS"]["value"]
        self.assertNotIn("FT7_SECRET", value)
        self.assertIn("https://plain.example/q.zip", value)
        self.assertIn("@plugins.example/p.zip", value)

    def test_token_only_userinfo_is_masked(self):
        value = self.mask(REVERSE_PROXY_HOST="https://ghp_TOKENLEAK@backend.example:8080")["REVERSE_PROXY_HOST"]["value"]
        self.assertNotIn("TOKENLEAK", value)

    def test_query_parameters_are_masked(self):
        value = self.mask(EXTERNAL_PLUGIN_URLS="https://h.example/p.zip?version=2&token=QLEAK&api_key=KLEAK&Password=PLEAK#frag")["EXTERNAL_PLUGIN_URLS"][
            "value"
        ]
        for leak in ("QLEAK", "KLEAK", "PLEAK"):
            self.assertNotIn(leak, value)
        self.assertIn("version=2", value)
        self.assertTrue(value.endswith("#frag"))

    def test_default_is_masked_too(self):
        config = {"EXTERNAL_PLUGIN_URLS": entry("", default="https://dl:DEFLEAK@h.example/p.zip")}
        self.assertNotIn("DEFLEAK", mask_config(config, SETTINGS)["EXTERNAL_PLUGIN_URLS"]["default"])

    def test_database_uri_query_password_is_masked_and_username_kept(self):
        value = self.mask(DATABASE_URI="postgresql://db-user@db.example/bunkerweb?sslmode=require&password=QUERYLEAK")["DATABASE_URI"]["value"]
        self.assertNotIn("QUERYLEAK", value)
        self.assertIn("db-user@db.example", value)
        value = self.mask(DATABASE_URI="mariadb+pymysql://bunkerweb:s3cr@t!@db:3306/db")["DATABASE_URI"]["value"]
        self.assertEqual(value, f"mariadb+pymysql://bunkerweb:{REDACTED}@db:3306/db")

    def test_header_setting_url_is_masked(self):
        value = self.mask(REVERSE_PROXY_HEADERS="X-Forwarded-For https://u:HDRLEAK@h.example/x;X-Api-Key abc")["REVERSE_PROXY_HEADERS"]["value"]
        self.assertNotIn("HDRLEAK", value)

    def test_plain_values_unchanged(self):
        config = self.mask(REVERSE_PROXY_HOST="http://backend:8080/path?a=1&b=2", USE_ANTIBOT="captcha")
        self.assertEqual(config["REVERSE_PROXY_HOST"]["value"], "http://backend:8080/path?a=1&b=2")
        self.assertEqual(config["USE_ANTIBOT"]["value"], "captcha")


if __name__ == "__main__":
    unittest.main()

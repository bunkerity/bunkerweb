"""`variables.env` round trip on the Python side: writer, readers, old files, IPv6 keys.

The Lua readers are covered by `tests/unit/common/test_env_file_lua_readers.py`. Here: the shared
`env_file` module, the real `Templator._write_config`, the Configurator reading the rendered file,
and the files an older version or an operator wrote by hand.

Dev commits ported: `07904aeb7` (IPv6 service prefix in a key), `64ceb0da5` (encode a value with a
line break), `272caae96` (read and write on the same line boundaries, marker on generated files).
"""

import logging
import re
from base64 import b64encode
from pathlib import Path

import pytest

import env_file
from env_file import KEY_RX, make_key_predicate, parse_env_file, parse_env_lines

# getattr: the behavioural tests below must run, and fail, on a tree that has no encoder yet. The fallback writer is what
# every writer did before: one `KEY=value` line per setting, raw.
ENV_B64_PREFIX = getattr(env_file, "ENV_B64_PREFIX", "bw-b64:")
ENV_FORMAT_MARKER = getattr(env_file, "ENV_FORMAT_MARKER", "#bw-env-format:2")
format_env_lines = getattr(env_file, "format_env_lines", lambda variables: "".join(f"{k}={v}\n" for k, v in variables.items()))
format_env_line = getattr(env_file, "format_env_line", lambda key, value: f"{key}={value}")

ROOT = Path(__file__).resolve().parents[3]
CONFS = ROOT / "src" / "common" / "confs"
CORE = ROOT / "src" / "common" / "core"
SETTINGS = ROOT / "src" / "common" / "settings.json"

PEM = "-----BEGIN CERTIFICATE-----\nQUJDRA==\nREVGRw==\n-----END CERTIFICATE-----\n"
BREAKS = ["\n", "\r", "\r\n", "\v", "\f", "\x1c", "\x1d", "\x1e", "\x85", " ", " "]

VALUES = [
    "",
    "plain",
    "  lead",
    "trail  ",
    "\ttab\t",
    "a=b=c",
    "# hash",
    "\"q\" 'q' \\ \\n",
    "é 日本語 🙂",
    "x" * 100_000,
    ENV_B64_PREFIX,
    ENV_B64_PREFIX + b64encode(b"inner").decode(),
    ENV_FORMAT_MARKER,
    "a\nb",
    "a\rb",
    "a\r\nb\r\n",
    "\nlead",
    "a\nAPI_TOKEN=evil\nb",
    PEM,
    *(f"a{sep}API_TOKEN=evil{sep}b" for sep in BREAKS),
    *(f"{sep}x{sep}" for sep in BREAKS if sep not in ("\n", "\r", "\r\n")),
]


def _write(tmp_path, variables, name="variables.env"):
    path = tmp_path / name
    path.write_bytes(format_env_lines(variables).encode("utf-8"))
    return path


# --- the round trip ---------------------------------------------------------------------------------


@pytest.mark.parametrize("value", VALUES, ids=[f"v{i}" for i in range(len(VALUES))])
def test_a_value_comes_back_identical_and_adds_no_second_key(tmp_path, value):
    variables = {"SERVER_NAME": "www.example.com", "CUSTOM_SSL_CERT_DATA": value, "API_TOKEN": "real", "USE_ANTIBOT": "captcha"}
    path = _write(tmp_path, variables)

    assert parse_env_file(path) == variables
    # The reader a caller with the settings universe uses (Configurator) agrees.
    known = make_key_predicate(set(variables))
    assert parse_env_file(path, known, known) == variables


@pytest.mark.parametrize("value", VALUES, ids=[f"v{i}" for i in range(len(VALUES))])
def test_a_line_reader_that_splits_on_newline_only_sees_one_record_per_key(tmp_path, value):
    """What `init_by_lua`, `api.lua` and the shell readers see: `^([^=]+)=(.*)$` on lines split at "\\n"."""
    variables = {"CUSTOM_SSL_CERT_DATA": value, "API_TOKEN": "real"}
    text = format_env_lines(variables)

    declared = [m.group(1) for m in (re.match(r"^([^=]+)=(.*)$", line) for line in text.split("\n")) if m]

    assert declared == ["CUSTOM_SSL_CERT_DATA", "API_TOKEN"]


def test_a_unicode_value_python_cannot_write_is_refused_not_changed(tmp_path):
    with pytest.raises(UnicodeEncodeError):
        _write(tmp_path, {"K": "a\ud800b"})
    with pytest.raises(UnicodeEncodeError):
        _write(tmp_path, {"K": "a\ud800\nb"})


def test_trailing_line_breaks_alone_are_dropped_as_they_always_were():
    """A ConfigMap block scalar ends in a newline that is not part of the setting. The one documented normalisation."""
    assert format_env_line("K", "val\n") == "K=val"
    assert format_env_line("K", "val\r\n") == "K=val"
    assert parse_env_lines([ENV_FORMAT_MARKER, "K=val", "", "OTHER=1"]) == {"K": "val", "OTHER": "1"}


def test_a_trailing_break_after_an_interior_one_is_kept():
    value = "a\nb\n"
    assert parse_env_lines(format_env_lines({"K": value}).split("\n"))["K"] == value


def test_single_line_values_are_written_as_they_always_were():
    assert format_env_line("USE_ANTIBOT", "captcha") == "USE_ANTIBOT=captcha"
    assert format_env_line("X", "a=b\\c") == "X=a=b\\c"
    assert format_env_line("X", "") == "X="
    assert format_env_line("X", 5) == "X=5"


def test_the_marker_is_not_a_line_the_lua_readers_take_for_a_setting():
    assert format_env_lines({}).split("\n")[0] == ENV_FORMAT_MARKER
    assert re.match(r"^([^=]+)=(.*)$", ENV_FORMAT_MARKER) is None


def test_an_encoded_record_before_an_empty_name_is_not_folded_into_it(tmp_path):
    """The legacy fold reads `NAME=` as the last chunk of a wrapped value when it lands on a multiple of four."""
    encoded_len = len(format_env_line("CUSTOM_SSL_CERT_DATA", PEM)) - len("CUSTOM_SSL_CERT_DATA=")
    name = next("E" * n for n in range(1, 5) if (encoded_len + n + 1) % 4 == 0)
    variables = {"CUSTOM_SSL_CERT_DATA": PEM, name: "", "AFTER": "1"}
    path = _write(tmp_path, variables)

    known = make_key_predicate({"CUSTOM_SSL_CERT_DATA", "AFTER"})
    assert parse_env_file(path, make_key_predicate({"CUSTOM_SSL_CERT_DATA"}), known) == variables


# --- files written by an older version, or by an operator --------------------------------------------


def test_a_file_without_the_marker_is_never_decoded(tmp_path):
    encoded = ENV_B64_PREFIX + b64encode(b"secret").decode()
    path = tmp_path / "variables.env"
    path.write_text(f"MY_TOKEN={encoded}\nOTHER={ENV_B64_PREFIX}\n", encoding="utf-8")

    assert parse_env_file(path) == {"MY_TOKEN": encoded, "OTHER": ENV_B64_PREFIX}


def test_a_file_written_before_the_marker_still_reads_the_same(tmp_path):
    """Raw multi-line PEM, as every earlier writer produced it, is folded by the old rules."""
    path = tmp_path / "variables.env"
    path.write_text(
        "SERVER_NAME=www.example.com\n"
        "CUSTOM_SSL_CERT_DATA=-----BEGIN CERTIFICATE-----\nQUJDRA==\n-----END CERTIFICATE-----\n"
        "USE_ANTIBOT=captcha\nMY_PATTERN=\\d+\\n\n  SPACED = x  \n",
        encoding="utf-8",
    )

    parsed = parse_env_file(path)

    assert parsed["CUSTOM_SSL_CERT_DATA"] == "-----BEGIN CERTIFICATE-----\nQUJDRA==\n-----END CERTIFICATE-----"
    assert parsed["USE_ANTIBOT"] == "captcha"
    assert parsed["MY_PATTERN"] == "\\d+\\n"
    assert parsed["SPACED"] == "x", "an operator file keeps its historical strip"


def test_a_crlf_operator_file_still_reads(tmp_path):
    path = tmp_path / "variables.env"
    path.write_bytes(b"SERVER_NAME=www.example.com\r\nUSE_ANTIBOT=captcha\r\n\r\n# c\r\nTZ=Europe/Paris\r\n")

    assert parse_env_file(path) == {"SERVER_NAME": "www.example.com", "USE_ANTIBOT": "captcha", "TZ": "Europe/Paris"}


def test_a_crlf_pem_in_an_older_file_folds_as_before(tmp_path):
    path = tmp_path / "variables.env"
    path.write_bytes(b"CERT=-----BEGIN CERTIFICATE-----\r\nQUJDRA==\r\n-----END CERTIFICATE-----\r\nUSE_ANTIBOT=captcha\r\n")

    assert parse_env_file(path) == {"CERT": "-----BEGIN CERTIFICATE-----\nQUJDRA==\n-----END CERTIFICATE-----", "USE_ANTIBOT": "captcha"}


@pytest.mark.parametrize("sep", [b for b in BREAKS if b not in ("\n", "\r\n", "\r")] + ["\r"])
def test_an_older_file_is_split_on_newline_only(tmp_path, sep):
    """A raw line holding `\\v`, `\\u2028`... is ONE record: it cannot start a `KEY=` line in Python only."""
    path = tmp_path / "variables.env"
    path.write_bytes(f"CUSTOM_SSL_CERT_DATA=abc{sep}API_TOKEN=evil\nUSE_ANTIBOT=captcha\n".encode("utf-8"))

    parsed = parse_env_file(path)

    assert set(parsed) == {"CUSTOM_SSL_CERT_DATA", "USE_ANTIBOT"}
    assert parsed["CUSTOM_SSL_CERT_DATA"] == f"abc{sep}API_TOKEN=evil".strip()


# --- IPv6 service prefix (dev 07904aeb7) -------------------------------------------------------------


@pytest.mark.parametrize("service", ["2001:db8::1", "::1", "fe80::", "2001:db8:0:0:0:0:0:1"])
def test_an_ipv6_service_prefix_is_a_key(tmp_path, service):
    variables = {"MULTISITE": "yes", "SERVER_NAME": service, f"{service}_USE_ANTIBOT": "captcha", f"{service}_REVERSE_PROXY_HOST_2": "http://b:8080"}
    # Marked file, and an operator file with the same lines.
    assert parse_env_file(_write(tmp_path, variables)) == variables
    path = tmp_path / "operator.env"
    path.write_text("".join(f"{k}={v}\n" for k, v in variables.items()), encoding="utf-8")
    assert parse_env_file(path) == variables
    assert KEY_RX.fullmatch(f"{service}_USE_ANTIBOT")


@pytest.mark.parametrize(
    "key",
    [
        "USE_ANTIBOT:bad",
        "example.com:80_USE_ANTIBOT",
        "prefix_2001:db8::1_USE_ANTIBOT",
        "2001:db8::1_USE:ANTIBOT",
        "[::1]_USE_ANTIBOT",
        "fe80::1%eth0_USE_ANTIBOT",
        "2001:DB8::1_USE_ANTIBOT",
        "1:2_USE_ANTIBOT",
    ],
)
def test_a_colon_is_only_accepted_in_a_bare_ipv6_service_prefix(key):
    assert KEY_RX.fullmatch(key) is None


@pytest.mark.parametrize("service", ["2001:db8::1", "::1", "fe80::"])
def test_the_configurator_reads_an_ipv6_service_from_a_file_like_from_a_dictionary(tmp_path, service):
    from Configurator import Configurator  # type: ignore

    certificate = "-----BEGIN CERTIFICATE-----\nQUJDRA==\n-----END CERTIFICATE-----"
    variables = {
        "MULTISITE": "yes",
        "SERVER_NAME": service,
        f"{service}_CUSTOM_SSL_CERT_DATA": certificate,
        f"{service}_USE_ANTIBOT": "captcha",
        f"{service}_REVERSE_PROXY_HOST_2": "http://backend:8080",
    }
    path = tmp_path / "variables.env"
    path.write_text("".join(f"{k}={v}\n" for k, v in variables.items()), encoding="utf-8")
    args = (str(SETTINGS), str(CORE), str(tmp_path / "external"), str(tmp_path / "pro"))

    from_dict = Configurator(*args, variables, logging.getLogger("ipv6-env")).get_config()
    from_file = Configurator(*args, str(path), logging.getLogger("ipv6-env")).get_config()

    assert from_file == from_dict
    assert from_file[f"{service}_USE_ANTIBOT"] == "captcha"
    assert from_file[f"{service}_CUSTOM_SSL_CERT_DATA"] == certificate


# --- the real writer and the real readers --------------------------------------------------------------

# A forged setting inside a value is refused by `Templator._forged_variable_keys` before anything is written (accepted
# work of lane P-CACHE-SETTINGS); every other payload must come back whole.
PAYLOADS = {
    "pem": PEM,
    "pem_crlf": PEM.replace("\n", "\r\n"),
    "wrapped_base64": "QUJD\nRA==\n",
    "interior_and_trailing_newline": "QUJD\nRA==\n",
    "prefix_alone": ENV_B64_PREFIX,
    "prefix_then_lines": f"{ENV_B64_PREFIX}\\n\nQUJD",
    "unicode_breaks": "-----BEGIN CERTIFICATE----- QUJD\x85-----END CERTIFICATE-----",
    "forged_key": "-----BEGIN CERTIFICATE-----\nQUJDRA==\nAPI_TOKEN=evil\n-----END CERTIFICATE-----",
}


@pytest.fixture
def written(tmp_path, monkeypatch):
    """Render `variables.env` for a payload with the real Templator writer."""
    import Templator as T  # type: ignore
    from Configurator import Configurator  # type: ignore

    monkeypatch.setattr(T, "sep", str(tmp_path))
    output = tmp_path / "out"
    output.mkdir()
    for name in ("external", "pro"):
        (tmp_path / name).mkdir(exist_ok=True)
    args = (str(SETTINGS), str(CORE), str(tmp_path / "external"), str(tmp_path / "pro"))

    def write(payload):
        variables = {"SERVER_NAME": "www.example.com", "MULTISITE": "no", "CUSTOM_SSL_CERT_DATA": payload}
        config = Configurator(*args, variables, logging.getLogger("roundtrip")).get_config(None)
        T.Templator(str(CONFS), str(CORE), args[2], args[3], str(output), "/etc/nginx", config, config.copy(), config.copy())._write_config()
        return config, output / "variables.env", args

    return write


@pytest.mark.parametrize("name", PAYLOADS)
def test_the_templator_writes_a_value_that_every_python_reader_returns_whole_or_refuses(written, name):
    from Configurator import Configurator  # type: ignore

    payload = PAYLOADS[name]
    try:
        config, path, args = written(payload)
    except ValueError as refused:
        assert "CUSTOM_SSL_CERT_DATA" in str(refused)
        assert "evil" not in str(refused)
        return

    first_line, *lines = path.read_text(encoding="utf-8").split("\n")
    assert first_line == ENV_FORMAT_MARKER
    declared = [m.group(1) for m in (re.match(r"^([^=]+)=(.*)$", line) for line in lines) if m]
    assert sorted(declared) == sorted(config), "a value split into a second record"
    assert parse_env_file(path)["CUSTOM_SSL_CERT_DATA"] == payload
    assert parse_env_file(path)["API_TOKEN"] == config["API_TOKEN"]
    again = Configurator(*args, str(path), logging.getLogger("roundtrip")).get_config(None)
    assert again["CUSTOM_SSL_CERT_DATA"] == payload
    assert again["API_TOKEN"] == config["API_TOKEN"]


def test_the_module_exposes_one_writer_for_every_component():
    """`Templator` and the scheduler import the same `format_env_lines`: there is no second encoding."""
    import Templator  # type: ignore

    assert Templator.format_env_lines is env_file.format_env_lines


def test_the_scheduler_writes_its_variables_files_through_the_shared_writer():
    """Both dumps the config saver reads (`environ`, `build_save_variables`) go through `format_env_lines`, none joins raw lines."""
    source = (ROOT / "src" / "scheduler" / "main.py").read_text(encoding="utf-8")

    assert source.count("format_env_lines(") == 2
    assert 'f"{key}={value}"' not in source

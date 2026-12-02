"""A setting value must come back from `variables.env` unchanged on the Python side AND on the Lua side.

`Templator._write_config` and the scheduler write the file with `env_file.format_env_lines`. Three
Lua readers consume the same file line by line (`^([^=]+)=(.*)$`): the two `init_by_lua` loaders
(`init-lua.conf`, `init-stream-lua.conf`) and the control-plane fallback in `api.lua`. A value with a
line break used to become several lines there, so one setting could declare another.

For hostile values (line breaks of every kind, edge whitespace, quotes, backslashes, `#`, `=`, empty,
very long, non-ASCII, a value that looks like the encoding) the value each reader returns must equal the
value written, or the write must be refused; never a different value, never a second key.

The Lua code under test is the shipped code: the "Load variables from disk" block of both confs and
`control_plane_variables_from_disk` of `api.lua` are cut out of the sources and run with `lua` (5.4: the
runner is not LuaJIT, the patterns used are the same) with only `ngx`, `logger` and `io` stubbed, as
`test_api_empty_internalstore_lua.py` does. Narrowing either block in the source fails the extraction here
rather than passing on a copy.
"""

import re
import shutil
import subprocess
from base64 import b64encode
from pathlib import Path

import pytest

import env_file
from env_file import parse_env_file

ROOT = Path(__file__).resolve().parents[3]
HTTP_CONF = ROOT / "src" / "common" / "confs" / "init-lua.conf"
STREAM_CONF = ROOT / "src" / "common" / "confs" / "init-stream-lua.conf"
API_LUA = ROOT / "src" / "bw" / "lua" / "bunkerweb" / "api.lua"

# getattr: the behavioural tests below must run, and fail, on a tree that has no encoder yet. The fallback writer is what
# every writer did before: one `KEY=value` line per setting, raw.
ENV_B64_PREFIX = getattr(env_file, "ENV_B64_PREFIX", "bw-b64:")
ENV_FORMAT_MARKER = getattr(env_file, "ENV_FORMAT_MARKER", "#bw-env-format:2")
format_env_lines = getattr(env_file, "format_env_lines", lambda variables: "".join(f"{k}={v}\n" for k, v in variables.items()))
format_env_line = getattr(env_file, "format_env_line", lambda key, value: f"{key}={value}")

pytestmark = pytest.mark.skipif(shutil.which("lua") is None, reason="the lua interpreter is not installed")

PEM = "-----BEGIN CERTIFICATE-----\nQUJDRA==\nAPI_TOKEN=evil\n-----END CERTIFICATE-----\n"

# name -> value. Every one must come back identical, or be refused when written.
HOSTILE = {
    "plain": "captcha",
    "empty": "",
    "equals": "a=b=c",
    "hash": "# not a comment",
    "quotes": "\"double\" 'single' `back`",
    "backslashes": "\\n \\\\ \\x00 \\u2028",
    "leading_space": "  lead",
    "trailing_space": "trail  ",
    "tab_edges": "\ttab\t",
    "lf": "a\nb",
    "cr": "a\rb",
    "crlf": "a\r\nb",
    "lf_then_forged_key": "a\nAPI_TOKEN=evil",
    "cr_then_forged_key": "a\rAPI_TOKEN=evil",
    "pem_with_forged_key": PEM,
    "vertical_tab": "a\vb",
    "form_feed": "a\fb",
    "file_separator": "a\x1cb",
    "group_separator": "a\x1db",
    "record_separator": "a\x1eb",
    "next_line": "a\x85b",
    "line_separator": "a b",
    "paragraph_separator": "a b",
    "nul": "a\x00b",
    "leading_lf": "\nlead",
    "edge_vertical_tab": "\vx\v",
    "non_ascii": "é 日本語 🙂",
    "very_long": "x" * 200_000,
    "very_long_multiline": ("line of text\n" * 20_000) + "end",
    "prefix_alone": ENV_B64_PREFIX,
    "prefix_with_text": ENV_B64_PREFIX + "not base64 ***",
    "prefix_valid_base64": ENV_B64_PREFIX + b64encode(b"inner").decode(),
    "marker_as_value": ENV_FORMAT_MARKER,
}

BASE64_DECODER = r"""
local alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
local function decode_base64(text)
    if #text % 4 ~= 0 or text:find("[^A-Za-z0-9+/=]") or text:find("=[^=]") then return nil end
    local out = {}
    for i = 1, #text, 4 do
        local n, pad = 0, 0
        for j = i, i + 3 do
            local c = text:sub(j, j)
            n = n * 64
            if c == "=" then pad = pad + 1 else n = n + alphabet:find(c, 1, true) - 1 end
        end
        out[#out + 1] = string.char((n >> 16) & 255, (n >> 8) & 255, n & 255):sub(1, 3 - pad)
    end
    return table.concat(out)
end
ngx = { ERR = 4, WARN = 5, NOTICE = 6, decode_base64 = decode_base64 }
ERR, WARN, NOTICE = ngx.ERR, ngx.WARN, ngx.NOTICE
WARNINGS = {}
logger = { log = function(_, level, message) WARNINGS[#WARNINGS + 1] = message end }

local function hex(text)
    return (text:gsub(".", function(c) return string.format("%02x", c:byte()) end))
end
local function dump(variables)
    local keys = {}
    for key in pairs(variables) do keys[#keys + 1] = key end
    table.sort(keys)
    for _, key in ipairs(keys) do print(hex(key) .. ":" .. hex(variables[key])) end
    print("warnings:" .. #WARNINGS)
end
"""


def _conf_block(conf: Path, path: Path) -> str:
    """The shipped loader of an init conf: from `local all_variables = {}` to its closing `end`, on `path`."""
    source = conf.read_text(encoding="utf-8")
    block = re.search(r"^\tlocal all_variables = \{\}\n.*?^\tend\n(?=\tlocal ok, new_variables = load_variables)", source, re.M | re.S)
    assert block, f"the variables loader is gone from {conf}"
    text = block.group(0)
    assert text.count('"/etc/nginx/variables.env"') == 1, "the loader reads another path now: adapt this harness"
    return text.replace('"/etc/nginx/variables.env"', f'"{path}"') + "\ndump(all_variables)\n"


def _api_block(path: Path) -> str:
    source = API_LUA.read_text(encoding="utf-8")
    body = re.search(r"^local function control_plane_variables_from_disk\(\).*?^end$", source, re.M | re.S)
    assert body, f"control_plane_variables_from_disk is gone from {API_LUA}"
    return f'local open = io.open\nlocal VARIABLES_PATH = "{path}"\n{body.group(0)}\ndump(control_plane_variables_from_disk())\n'


def _run_lua(script: str) -> dict:
    result = subprocess.run(["lua", "-e", BASE64_DECODER + script], capture_output=True, text=True, timeout=120)
    assert result.returncode == 0, result.stderr
    seen = {}
    for line in result.stdout.splitlines():
        if line.startswith("warnings:"):
            continue
        key, _, value = line.partition(":")
        seen[bytes.fromhex(key).decode("utf-8")] = bytes.fromhex(value).decode("utf-8")
    return seen


READERS = {
    "init-lua.conf": lambda path: _conf_block(HTTP_CONF, path),
    "init-stream-lua.conf": lambda path: _conf_block(STREAM_CONF, path),
    "api.lua": _api_block,
}


def _write(tmp_path, variables) -> Path:
    path = tmp_path / "variables.env"
    path.write_bytes(format_env_lines(variables).encode("utf-8"))
    return path


@pytest.mark.parametrize("reader", READERS)
@pytest.mark.parametrize("name", HOSTILE)
def test_a_hostile_value_comes_back_identical_from_every_reader(tmp_path, reader, name):
    value = HOSTILE[name]
    variables = {"SERVER_NAME": "www.example.com", "API_WHITELIST_IP": "127.0.0.0/8", "API_TOKEN": value, "USE_ANTIBOT": "captcha"}
    path = _write(tmp_path, variables)

    seen = _run_lua(READERS[reader](path))

    expected = variables if reader != "api.lua" else {key: variables[key] for key in ("API_WHITELIST_IP", "API_TOKEN")}
    assert seen == expected
    assert set(seen) <= set(variables), "a value declared a second key"
    # Python reads the same file to the same values.
    assert parse_env_file(path) == variables


@pytest.mark.parametrize("reader", READERS)
def test_a_value_before_a_known_key_does_not_add_a_setting(tmp_path, reader):
    """The injection itself: `API_TOKEN=evil` inside a PEM must stay inside the value."""
    variables = {"CUSTOM_SSL_CERT_DATA": PEM, "API_WHITELIST_IP": "127.0.0.0/8", "API_TOKEN": "real"}
    path = _write(tmp_path, variables)

    seen = _run_lua(READERS[reader](path))

    assert seen["API_TOKEN"] == "real"
    assert "evil" not in seen["API_TOKEN"]
    if reader != "api.lua":
        assert seen["CUSTOM_SSL_CERT_DATA"] == PEM


@pytest.mark.parametrize("reader", READERS)
def test_a_file_without_the_marker_is_never_decoded(tmp_path, reader):
    """An operator or older file may hold `bw-b64:` text as data: the Lua readers keep it as written."""
    encoded = ENV_B64_PREFIX + b64encode(b"decoded").decode()
    path = tmp_path / "variables.env"
    path.write_text(f"API_WHITELIST_IP=127.0.0.0/8\nAPI_TOKEN={encoded}\n", encoding="utf-8")

    seen = _run_lua(READERS[reader](path))

    assert seen["API_TOKEN"] == encoded
    assert parse_env_file(path)["API_TOKEN"] == encoded


@pytest.mark.parametrize("reader", READERS)
@pytest.mark.parametrize(
    "first_line",
    ["\n", "# bw-env-format:2\n", "#bw-env-format:3\n", " #bw-env-format:2\n"],
    ids=["blank_first_line", "wrong_spacing", "wrong_version", "leading_space"],
)
def test_only_the_exact_marker_on_the_first_line_turns_decoding_on(tmp_path, reader, first_line):
    encoded = ENV_B64_PREFIX + b64encode(b"decoded").decode()
    path = tmp_path / "variables.env"
    path.write_text(f"{first_line}{ENV_FORMAT_MARKER}\nAPI_WHITELIST_IP=127.0.0.0/8\nAPI_TOKEN={encoded}\n", encoding="utf-8")

    assert _run_lua(READERS[reader](path))["API_TOKEN"] == encoded
    assert parse_env_file(path)["API_TOKEN"] == encoded


@pytest.mark.parametrize("reader", READERS)
def test_a_crlf_marker_line_still_marks_the_file(tmp_path, reader):
    encoded = ENV_B64_PREFIX + b64encode(b"decoded").decode()
    path = tmp_path / "variables.env"
    path.write_bytes(f"{ENV_FORMAT_MARKER}\r\nAPI_WHITELIST_IP=127.0.0.0/8\nAPI_TOKEN={encoded}\n".encode())

    assert _run_lua(READERS[reader](path))["API_TOKEN"] == "decoded"
    assert parse_env_file(path)["API_TOKEN"] == "decoded"


@pytest.mark.parametrize("reader", READERS)
def test_a_malformed_encoding_is_kept_as_written_and_warned_about(tmp_path, reader):
    path = tmp_path / "variables.env"
    path.write_text(f"{ENV_FORMAT_MARKER}\nAPI_WHITELIST_IP=127.0.0.0/8\nAPI_TOKEN={ENV_B64_PREFIX}***\n", encoding="utf-8")
    script = READERS[reader](path)

    result = subprocess.run(["lua", "-e", BASE64_DECODER + script], capture_output=True, text=True, timeout=120)

    assert result.returncode == 0, result.stderr
    assert "warnings:1" in result.stdout.splitlines()
    assert _run_lua(script)["API_TOKEN"] == f"{ENV_B64_PREFIX}***"


# ---- line endings: one file, four readers --------------------------------------------------------------------------
#
# A marked file may reach a reader with CRLF line endings (an operator edited a pushed copy on Windows, a ConfigMap
# mounted with CRLF, a writer that translates "\n"). io.lines() in Lua ends a line at "\n" only, so the "\r" stays in
# the capture `(.*)`: a server name or a path that ends in an invisible "\r" matches nothing. Python drops one
# trailing "\r" per record (`env_file._physical_line`); every Lua reader of a marked file must do the same, in front of
# a `bw-b64:` value too (`decode_base64("YQ==\r")` is nil, so the value would stay encoded).

READER_KEYS = ("API_WHITELIST_IP", "API_TOKEN")  # api.lua keeps only these two settings

TOKENS = {
    "plain": "tok",
    "empty": "",
    "trailing_space": "tok ",
    "leading_space": " tok",
    "equals": "a=b",
    "multiline_encoded": "line1\nline2",
    "pem_with_forged_key": PEM,
    "prefix_alone": ENV_B64_PREFIX,
    "prefix_valid_base64": ENV_B64_PREFIX + b64encode(b"inner").decode(),
    "non_ascii": "é 日本語",
}


def _fixture_variables(token: str) -> dict:
    # API_TOKEN comes last: the "last line without a newline" variants end on it.
    return {
        "SERVER_NAME": "site.example",
        "API_WHITELIST_IP": "127.0.0.0/8",
        "EMPTY": "",
        "SPACED": "x ",
        "ENCODED": "a\nb",
        "API_TOKEN": token,
    }


def _with_endings(text: str, endings: str) -> bytes:
    """Re-terminate the lines of a generated file (LF, no raw "\\r" inside: values with breaks are encoded)."""
    lines = text.split("\n")[:-1]
    if endings == "lf":
        out = "\n".join(lines) + "\n"
    elif endings == "crlf":
        out = "\r\n".join(lines) + "\r\n"
    elif endings == "lf_no_final_newline":
        out = "\n".join(lines)
    elif endings == "crlf_no_final_newline":
        out = "\r\n".join(lines)
    elif endings == "crlf_final_cr_without_lf":
        out = "\r\n".join(lines) + "\r"
    elif endings == "mixed":
        out = "".join(line + ("\r\n" if i % 2 else "\n") for i, line in enumerate(lines))
    else:  # pragma: no cover
        raise AssertionError(endings)
    return out.encode("utf-8")


ENDINGS = ["lf", "crlf", "lf_no_final_newline", "crlf_no_final_newline", "crlf_final_cr_without_lf", "mixed"]


def _readers_see(path, reader):
    return _run_lua(READERS[reader](path))


@pytest.mark.parametrize("endings", ENDINGS)
@pytest.mark.parametrize("token", TOKENS)
def test_a_marked_file_reads_the_same_whatever_its_line_endings_in_all_four_readers(tmp_path, endings, token):
    variables = _fixture_variables(TOKENS[token])
    path = tmp_path / "variables.env"
    path.write_bytes(_with_endings(format_env_lines(variables), endings))

    python_sees = parse_env_file(path)
    assert python_sees == variables, "the Python reader is the reference"

    for reader in READERS:
        seen = _readers_see(path, reader)
        expected = python_sees if reader != "api.lua" else {key: python_sees[key] for key in READER_KEYS}
        assert seen == expected, f"{reader} differs from Python on {endings}"


@pytest.mark.parametrize("reader", READERS)
def test_a_marked_crlf_server_name_has_no_carriage_return(tmp_path, reader):
    """The reported symptom: `SERVER_NAME=site.example\\r` matches no host."""
    path = tmp_path / "variables.env"
    path.write_bytes(f"{ENV_FORMAT_MARKER}\r\nSERVER_NAME=site.example\r\nAPI_WHITELIST_IP=127.0.0.0/8\r\nAPI_TOKEN=t\r\n".encode())

    seen = _readers_see(path, reader)

    assert seen["API_TOKEN"] == "t"
    assert seen["API_WHITELIST_IP"] == "127.0.0.0/8"
    if reader != "api.lua":
        assert seen["SERVER_NAME"] == "site.example"


@pytest.mark.parametrize("reader", READERS)
def test_only_one_carriage_return_is_dropped_per_record_like_python(tmp_path, reader):
    path = tmp_path / "variables.env"
    path.write_bytes(f"{ENV_FORMAT_MARKER}\nAPI_WHITELIST_IP=127.0.0.0/8\r\r\nAPI_TOKEN=t\r\r\n".encode())

    seen = _readers_see(path, reader)

    assert parse_env_file(path)["API_TOKEN"] == "t\r"
    assert seen["API_TOKEN"] == "t\r"
    assert seen["API_WHITELIST_IP"] == "127.0.0.0/8\r"


@pytest.mark.parametrize("endings", ["lf", "crlf"])
@pytest.mark.parametrize("reader", READERS)
def test_an_unmarked_file_is_read_exactly_as_before(tmp_path, reader, endings):
    """Format 1 (no marker): nothing is decoded, nothing is trimmed, and the Lua readers keep the "\\r" of a CRLF
    line as they always did. Pinned so a future change of the marked path cannot leak into it. (Python strips it:
    an old difference outside this change.)"""
    variables = {
        "SERVER_NAME": "site.example",
        "API_WHITELIST_IP": "127.0.0.0/8",
        "EMPTY": "",
        "SPACED": "x ",
        "API_TOKEN": ENV_B64_PREFIX + b64encode(b"decoded").decode(),
    }
    suffix = "\r" if endings == "crlf" else ""
    path = tmp_path / "variables.env"
    path.write_bytes("".join(f"{key}={value}{suffix}\n" for key, value in variables.items()).encode("utf-8"))

    seen = _readers_see(path, reader)

    expected = {key: value + suffix for key, value in variables.items()}
    if reader == "api.lua":
        expected = {key: expected[key] for key in READER_KEYS}
    assert seen == expected

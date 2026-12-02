"""`_config_with_api_token` must write the instance token the way the file it rewrites is read.

A `variables.env` written by `format_env_lines` starts with `#bw-env-format:2`, and the Lua readers decode a value that begins with
`bw-b64:`. The push job replaces the `API_TOKEN=` line of that file with the instance's own credential: a raw `API_TOKEN=bw-b64:...`
would reach the instance as another bearer. An unmarked file is never decoded, so it keeps the raw line.
"""

import ast
import importlib.util
from base64 import b64encode
from pathlib import Path

import pytest

from env_file import ENV_B64_PREFIX, ENV_FORMAT_MARKER, format_env_lines, parse_env_file

ROOT = Path(__file__).resolve().parents[3]
JOB_PATH = ROOT / "src" / "common" / "core" / "jobs" / "jobs" / "push-configs.py"

_spec = importlib.util.spec_from_file_location("lua_readers_harness", ROOT / "tests" / "unit" / "common" / "test_env_file_lua_readers.py")
_readers = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_readers)

VARIABLES = {"SERVER_NAME": "www.example.com", "API_WHITELIST_IP": "127.0.0.0/8", "API_TOKEN": "old-token", "USE_ANTIBOT": "captcha"}

TOKENS = {
    "ordinary": "s3cr3t-token_value",
    "prefix_alone": ENV_B64_PREFIX,
    "prefix_valid_base64": ENV_B64_PREFIX + b64encode(b"another-bearer").decode(),
    "prefix_invalid_base64": ENV_B64_PREFIX + "not base64 ***",
    "equals": "a=b=c",
    "hash": "#token",
    "spaces": "  two words  ",
    "quotes": "\"q\" 'q' `q`",
    "vertical_tab": "a\vb",
    "next_line": "a\x85b",
    "non_ascii": "é日本語",
    "empty": "",
}


def _config_with_api_token():
    """The shipped function, with the `env_file` import lines of the job, without loading the rest of the job."""
    tree = ast.parse(JOB_PATH.read_text(encoding="utf-8"), filename=str(JOB_PATH))
    body = [node for node in tree.body if isinstance(node, ast.ImportFrom) and node.module == "env_file"]
    body += [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "_config_with_api_token"]
    assert body and isinstance(body[-1], ast.FunctionDef), "_config_with_api_token is gone from push-configs.py"
    namespace: dict = {}
    exec(compile(ast.Module(body=body, type_ignores=[]), str(JOB_PATH), "exec"), namespace)  # noqa: S102
    return namespace["_config_with_api_token"]


def _expected(token):
    return {**VARIABLES, "API_TOKEN": token}


@pytest.mark.parametrize("reader", _readers.READERS)
@pytest.mark.parametrize("name", TOKENS)
def test_a_token_reaches_every_reader_of_a_marked_file_exactly(tmp_path, reader, name):
    token = TOKENS[name]
    pushed = _config_with_api_token()(format_env_lines(VARIABLES).encode(), token)
    path = tmp_path / "variables.env"
    path.write_bytes(pushed)

    seen = _readers._run_lua(_readers.READERS[reader](path))

    expected = _expected(token)
    if reader == "api.lua":
        expected = {key: expected[key] for key in ("API_WHITELIST_IP", "API_TOKEN")}
    assert seen == expected
    assert parse_env_file(path) == _expected(token)
    assert pushed.startswith(ENV_FORMAT_MARKER.encode() + b"\n")


@pytest.mark.parametrize("name", TOKENS)
def test_a_marked_file_without_a_token_line_gets_an_exact_one(tmp_path, name):
    token = TOKENS[name]
    variables = {key: value for key, value in VARIABLES.items() if key != "API_TOKEN"}
    path = tmp_path / "variables.env"
    path.write_bytes(_config_with_api_token()(format_env_lines(variables).encode(), token))

    assert parse_env_file(path) == {**variables, "API_TOKEN": token}


@pytest.mark.parametrize("reader", _readers.READERS)
def test_a_crlf_marked_file_gets_a_token_line_that_ends_in_lf_and_reads_exactly(tmp_path, reader):
    token = ENV_B64_PREFIX + b64encode(b"another-bearer").decode()
    data = f"{ENV_FORMAT_MARKER}\r\nAPI_WHITELIST_IP=127.0.0.0/8\r\nAPI_TOKEN=old\r\n".encode()
    pushed = _config_with_api_token()(data, token)
    path = tmp_path / "variables.env"
    path.write_bytes(pushed)

    seen = _readers._run_lua(_readers.READERS[reader](path))

    assert seen["API_TOKEN"] == token
    assert pushed.count(b"\r\n") == 2  # the marker and the whitelist line are untouched, the token line is LF


@pytest.mark.parametrize("token", ["a\nb", "a\rb", "a\r\nb", "\n"])
def test_a_token_with_a_line_break_is_still_refused(token):
    for data in (format_env_lines(VARIABLES).encode(), b"API_TOKEN=old\n", b""):
        with pytest.raises(ValueError, match="newline"):
            _config_with_api_token()(data, token)


@pytest.mark.parametrize("name", TOKENS)
def test_an_unmarked_file_is_rewritten_as_before(name):
    token = TOKENS[name]
    rewrite = _config_with_api_token()

    assert rewrite(b"SERVER_NAME=x\nAPI_TOKEN=old\nUSE_ANTIBOT=no\n", token) == f"SERVER_NAME=x\nAPI_TOKEN={token}\nUSE_ANTIBOT=no\n".encode()
    assert rewrite(b"SERVER_NAME=x", token) == f"SERVER_NAME=x\nAPI_TOKEN={token}\n".encode()
    assert rewrite(b"", token) == f"API_TOKEN={token}\n".encode()
    assert rewrite(b"API_TOKEN=old\r\n", token) == f"API_TOKEN={token}\r\n".encode()


def test_a_marker_that_is_not_on_the_first_line_does_not_mark_the_file():
    data = f"SERVER_NAME=x\n{ENV_FORMAT_MARKER}\nAPI_TOKEN=old\n".encode()
    token = ENV_B64_PREFIX + "abcd"

    assert _config_with_api_token()(data, token) == f"SERVER_NAME=x\n{ENV_FORMAT_MARKER}\nAPI_TOKEN={token}\n".encode()

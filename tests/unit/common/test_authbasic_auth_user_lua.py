"""authbasic hands the name it checked to the access log through ``$auth_user``.

After a good login the plugin writes ``ngx.var.auth_user``, the variable PRO login plugins write;
core copies it into ``$bw_auth_user`` at the end of the access phase (``access-lua.conf``), so
authbasic needs no write of its own to a second variable. A rejected credential writes nothing,
and ``$remote_user`` is never written: nginx refuses it at runtime and it is the client's text.

Runs the real plugin under plain Lua, see ``test_authbasic_harness``.
"""

import os
import re
from pathlib import Path

import pytest
from test_authbasic_harness import requires_lua, run
from phase_lua import read_conf  # type: ignore  (tests/unit is on the path)

pytestmark = requires_lua

ROOT = Path(__file__).resolve().parents[3]
ACCESS_LUA = Path(os.environ.get("BW_UNIT_ACCESS_LUA_CONF") or ROOT / "src" / "common" / "confs" / "server-http" / "access-lua.conf")

SCOPE = r"""
VARIABLES = { USE_AUTH_BASIC = "yes" }
MULTI_VARS = { global = { USE_AUTH_BASIC = "yes", AUTH_BASIC_LOCATION = "%s",
                          AUTH_BASIC_USER = "alice", AUTH_BASIC_PASSWORD = "secret",
                          AUTH_BASIC_USER_1 = "a b", AUTH_BASIC_PASSWORD_1 = "pw" } }
PLUGIN:new(ctx()):init()
"""


def request(header, uri="/", location="sitewide", pre=""):
    auth = f"HEADERS = {{ authorization = {header} }}" if header else "HEADERS = {}"
    return run(
        "authbasic",
        SCOPE % location + pre + f"""
{auth}
local r = PLUGIN:new(ctx({{ uri = "{uri}" }})):access()
emit("status", r.status) emit("msg", r.msg)
emit("auth_user", ngx.var.auth_user) emit("bw_auth_user", ngx.var.bw_auth_user) emit("remote_user", ngx.var.remote_user)
""",
    )


def test_a_good_login_writes_the_validated_name_to_auth_user():
    out = request('basic_auth("alice", "secret")')
    assert out["status"] == "nil"
    assert out["auth_user"] == "alice"


def test_the_core_copy_is_the_only_writer_of_bw_auth_user_and_remote_user_is_never_written():
    out = request('basic_auth("alice", "secret")')
    assert out["bw_auth_user"] == "nil"
    assert out["remote_user"] == "nil"


def test_the_name_is_the_configured_one_not_the_text_of_the_header():
    # A configured name is printed as configured; the log map decides later whether it fits the class.
    assert request('basic_auth("a b", "pw")')["auth_user"] == "a b"


@pytest.mark.parametrize(
    "header",
    ['basic_auth("alice", "wrong")', 'basic_auth("mallory", "secret")', '"Bearer abc"', '"Basic " .. ngx.encode_base64("nocolon")', None],
    ids=["wrong password", "unknown user", "wrong scheme", "malformed", "no header"],
)
def test_a_rejected_credential_writes_nothing(header):
    out = request(header)
    assert out["status"] == "401"
    assert out["auth_user"] == "nil"
    assert out["bw_auth_user"] == "nil"
    assert out["remote_user"] == "nil"


def test_a_request_outside_the_protected_scope_writes_nothing():
    out = request('basic_auth("alice", "secret")', uri="/open", location="=/admin")
    assert out["msg"] == "URI outside protected scope"
    assert out["auth_user"] == "nil"


def test_a_disabled_service_writes_nothing():
    out = run(
        "authbasic",
        r"""
VARIABLES = { USE_AUTH_BASIC = "no" }
HEADERS = { authorization = basic_auth("alice", "secret") }
PLUGIN:new(ctx()):access()
emit("auth_user", ngx.var.auth_user)
""",
    )
    assert out["auth_user"] == "nil"


def test_a_second_login_on_the_same_variable_table_overwrites_the_first():
    # The last write wins: nothing keeps an earlier identity once a plugin later in the order writes one.
    out = request('basic_auth("a b", "pw")', pre='ngx.var.auth_user = "earlier"\n')
    assert out["auth_user"] == "a b"


def test_a_refused_variable_write_still_counts_the_login():
    # An instance upgraded before its configuration declares $auth_user refuses the write: the login must go through.
    out = request(
        'basic_auth("alice", "secret")',
        pre="ngx.var = setmetatable({}, { __newindex = function() error('variable \"auth_user\" not found for writing') end })\n",
    )
    assert out["status"] == "nil"
    assert out["msg"] == "authenticated user alice"


# --------------------------------------------------------------------------- the core copy


def access_block():
    return read_conf(ACCESS_LUA)


def test_core_copies_auth_user_into_bw_auth_user_once_and_only_when_it_is_not_empty():
    text = access_block()
    assert len(re.findall(r"ngx\.var\.bw_auth_user\s*=", text)) == 1
    assert len(re.findall(r"ngx\.var\.auth_user\b", text)) == 1, "core reads auth_user once and never writes it"
    assert not re.search(r"ngx\.var\.auth_user\s*=(?!=)", text)
    copy = re.search(r"local (\w+) = ngx\.var\.auth_user\s*\n\s*if \1 and \1 ~= \"\" then\s*\n\s*ngx\.var\.bw_auth_user = \1\s*\n\s*end", text)
    assert copy, "the copy must be guarded by a non-empty check"


def test_the_copy_runs_after_the_plugin_loop_and_before_the_session_and_the_exit():
    text = access_block()
    copy = text.index("ngx.var.bw_auth_user =")
    assert text.index("called access() methods of plugins") < copy
    assert copy < text.index("save_session(ctx)")
    assert copy < text.index("return exit(status)")
    assert copy < text.index("return ngx_redirect(")


def test_core_never_touches_remote_user():
    assert "remote_user" not in access_block()

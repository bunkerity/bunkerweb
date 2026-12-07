"""A short operator-chosen SESSIONS_SECRET is warned about at init, never refused."""

import json
import os
from pathlib import Path

import pytest
from _lua_state_helpers import BASE_LUA, CORE, LUA, PLUGIN_LUA, ROOT, last_json, run_lua  # type: ignore
from test_sessions_coverage_lua import BOUNDARIES, NEW  # type: ignore

pytestmark = pytest.mark.skipif(LUA is None, reason="no lua interpreter on PATH")

# BW_UNIT_LUA_CORE_DIR points the run at another tree with the same <plugin>/<plugin>.lua layout (see _lua_request_helpers)
MODULE = Path(os.environ.get("BW_UNIT_LUA_CORE_DIR") or CORE) / "sessions" / "sessions.lua"


def run(body):
    script = BASE_LUA + PLUGIN_LUA + f"\nLUA_ROOT={json.dumps(str(ROOT / 'src/bw/lua'))}\n" + BOUNDARIES
    return last_json(run_lua(script + f"\nlocal plugin=dofile({json.dumps(str(MODULE))})\n" + body))


def lua_string(value):
    """A Lua string literal made of decimal byte escapes, so multibyte text reaches Lua as its UTF-8 bytes."""
    return '"' + "".join(f"\\{byte:03d}" for byte in value.encode("utf-8")) + '"'


def init_with(secret):
    return run(NEW + f"VARIABLES.SESSIONS_SECRET={lua_string(secret)}\nlocal r=p:init()\nemit({{ret=r.ret,logs=LOGS,secret=CONFIG}})")


def warnings(out):
    return [msg for level, msg in out["logs"] if level == "WARN" and "SESSIONS_SECRET" in msg]


@pytest.mark.parametrize("secret", ["s3cr3t!", "9", "Zk9" * 5, "x" * 15, "é" * 8, "é" * 15, "€" * 15, "😀" * 15])
def test_a_short_secret_is_warned_about_and_still_used(secret):
    out = init_with(secret)

    assert out["ret"] is True
    assert len(warnings(out)) == 1 and "16" in warnings(out)[0]
    assert all(secret not in msg for _, msg in out["logs"])  # the value itself is never logged
    assert out["secret"]["secret"] == secret


@pytest.mark.parametrize("secret", ["x" * 16, "a-long-enough-secret-value-123", "random", "é" * 16, "€" * 16, "😀" * 16, "é" * 8 + "x" * 8])
def test_a_long_enough_secret_or_random_is_not_warned_about(secret):
    assert warnings(init_with(secret)) == []

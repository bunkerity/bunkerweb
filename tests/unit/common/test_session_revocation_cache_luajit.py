"""Real vendored session, revocation and shm paths; crypto, JSON and base64 request boundaries stubbed.

The check is behavioural so it survives library bumps: a cookie saved by one worker is destroyed by that worker, then another
worker (its own copy of the library, so its own LRU caches, sharing only the revocation shm zone) must refuse the same cookie.
"""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from test_sessions_coverage_lua import NEW, run

ROOT = Path(__file__).resolve().parents[3]
LUAJIT = os.environ.get("BW_LUAJIT") or shutil.which("luajit")
VENDOR = Path(os.environ.get("BW_DEPSESS_VENDOR", ROOT / "src/deps/src/lua-resty-session"))

SCRIPT = r"""
local bit = require "bit"
local values = {}
local dict = {
    get = function(_, key) return values[key] end,
    set = function(_, key, value) if not DROP_WRITES then values[key] = value end return true end,
    add = function(_, key, value) if values[key] then return false, "exists" end values[key] = value return true end,
    replace = function(_, key, value) if values[key] == nil then return false, "not found" end values[key] = value return true end,
    delete = function(_, key) values[key] = nil return true end,
    ttl = function() return 0 end,
    expire = function() return true end,
}
ngx = {
    req={clear_header=function() end,set_header=function() end}, header={}, var={},
    time=function() return 1000 end, now=function() return 1000 end, log=function() end,
    shared={sessions_revocation=dict},
}
local utils = require "resty.session.utils"
-- Crypto, JSON and base64 belong to OpenSSL and nginx: deterministic stand-ins, no cookie is really encrypted.
local counter = 0
local function digest(value)
    local out = {}
    for i = 1, 32 do out[i] = 0 end
    for i = 1, #value do
        local slot = (i - 1) % 32 + 1
        out[slot] = (out[slot] * 31 + value:byte(i) + i) % 256
    end
    return string.char(unpack(out))
end
utils.rand_bytes = function(n) counter = counter + 1 return digest("rand" .. counter):rep(n):sub(1, n) end
utils.sha256 = digest
utils.hmac_sha256 = function(key, msg) return digest(key .. "|" .. msg) end
utils.derive_hmac_sha256_key = function(ikm, nonce) return ikm .. nonce end
utils.derive_aes_gcm_256_key_and_iv = function(ikm, sid) return ikm .. sid, nil, "iv" end
utils.encrypt_aes_256_gcm = function(key, iv, data, aad) return data, nil, digest(key .. iv .. aad .. data):sub(1, 16) end
utils.decrypt_aes_256_gcm = function(key, iv, data, aad, tag)
    if digest(key .. iv .. aad .. data):sub(1, 16) ~= tag then return nil, "bad tag" end
    return data
end
local encoded = {}
utils.encode_json = function(value) encoded[#encoded + 1] = value return "{" .. #encoded .. "}" end
utils.decode_json = function(text) return encoded[tonumber(text:match("^{(%d+)}$"))] end
local ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
utils.encode_base64url = function(raw)
    local out = {}
    for i = 1, #raw, 3 do
        local a, b, c = raw:byte(i, i + 2)
        local n = bit.lshift(a, 16) + bit.lshift(b or 0, 8) + (c or 0)
        for j = 0, (c and 3) or (b and 2) or 1 do
            local idx = bit.band(bit.rshift(n, 18 - 6 * j), 63) + 1
            out[#out + 1] = ALPHABET:sub(idx, idx)
        end
    end
    return table.concat(out)
end
utils.decode_base64url = function(text)
    local out, acc, bits = {}, 0, 0
    for i = 1, #text do
        local idx = ALPHABET:find(text:sub(i, i), 1, true)
        if not idx then return nil, "bad base64" end
        acc, bits = acc * 64 + (idx - 1), bits + 6
        if bits >= 8 then
            bits = bits - 8
            out[#out + 1] = string.char(math.floor(acc / 2 ^ bits) % 256)
            acc = acc % 2 ^ bits
        end
    end
    return table.concat(out)
end
local function worker()
    package.loaded["resty.session"] = nil
    local lib = require "resty.session"
    lib.init(CONFIG)
    return lib
end
local first, second = worker(), worker()
local saved = first.new()
saved:set("user", "alice")
assert(saved:save())
local set_cookie = ngx.header["Set-Cookie"]
local cookie = assert((type(set_cookie) == "table" and set_cookie[1] or set_cookie):match("^sid=([^;]+)"))
local function open_in_second_worker()
    ngx.var.cookie_sid = cookie
    local s = second.new()
    local ok, err = s:open()
    return ok, err, s:get("user")
end
local ok, err, user = open_in_second_worker()
assert(ok and user == "alice", "worker rejected a live cookie: " .. tostring(err))
assert(saved:destroy())
ok, err = open_in_second_worker()
if DROP_WRITES then
    assert(ok, "control: nothing was revoked, the cookie must still open")
else
    assert(not ok and tostring(err):find("revoked", 1, true), "worker accepted revoked cookie: " .. tostring(ok) .. " " .. tostring(err))
end
print("OK")
"""


def run_session_worker_script(use_default_error_ttl, drop_writes=False):
    config = run(NEW + "p:init() emit(CONFIG)")
    if use_default_error_ttl:
        config.pop("revocation_error_cache_ttl")
    # Omit the override in the upstream-default case: lua-resty-session 4.3.0 failed with only the error-cache TTL positive.
    settings = "\n".join(f"CONFIG[{json.dumps(key)}]={config[key]}" for key in ("revocation_cache_ttl", "revocation_error_cache_ttl") if key in config)
    prelude = (
        f"package.path={json.dumps(str(VENDOR / 'lib/?.lua') + ';' + str(ROOT / 'src/deps/src/lua-resty-lrucache/lib/?.lua') + ';')} .. package.path\n"
        'CONFIG={storage="cookie",secret="fixture-secret",cookie_name="sid",revocation="shm",revocation_fail_mode="open",'
        'shm={zone="sessions_revocation",prefix="revoked_"}}\n'
        f"DROP_WRITES={'true' if drop_writes else 'false'}\n" + settings + "\n"
    )
    return subprocess.run([str(LUAJIT), "-"], input=prelude + SCRIPT, capture_output=True, text=True, timeout=30)


@pytest.mark.skipif(not LUAJIT, reason="no LuaJIT on PATH (BW_LUAJIT)")
@pytest.mark.parametrize("use_default_error_ttl", [False, True], ids=["configured", "upstream-default"])
def test_destroy_reaches_another_worker_immediately(use_default_error_ttl):
    result = run_session_worker_script(use_default_error_ttl)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.strip() == "OK"


@pytest.mark.skipif(not LUAJIT, reason="no LuaJIT on PATH (BW_LUAJIT)")
def test_control_a_lost_revocation_write_leaves_the_cookie_usable():
    """The script must be able to fail: with the shm writes dropped, the second worker keeps accepting the cookie."""
    result = run_session_worker_script(False, drop_writes=True)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stdout.strip() == "OK"

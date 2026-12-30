"""A settings apply without a reload runs ``init()`` again on top of the store the previous ``init()`` filled.

Each certificate plugin must then serve what is on disk now: the renewed certificate, nothing for a service that gave
it up, and never a certificate with a key that is not its own. Every case drives the real plugin file through
``init()`` and the TLS phases, with the store, the files and the settings stubbed.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

CORE = Path(__file__).resolve().parents[3] / "src" / "common" / "core"
LUA = shutil.which("lua") or shutil.which("luajit")

HARNESS = r"""
local core, id = arg[1], arg[2]
local files, store, sni = {}, {}, nil
local variables = {
  global = { MULTISITE = "yes", SERVER_NAME = "a.test b.test", DISABLE_DEFAULT_SERVER = "no" },
}
local setting = ({ customcert = "USE_CUSTOM_SSL", selfsigned = "GENERATE_SELF_SIGNED_SSL", letsencrypt = "AUTO_LETS_ENCRYPT" })[id]
for _, name in ipairs({ "a.test", "b.test" }) do
  variables[name] = {
    SERVER_NAME = name,
    LETS_ENCRYPT_CHALLENGE = "http",
    LETS_ENCRYPT_DNS_PROVIDER = "",
    USE_LETS_ENCRYPT_WILDCARD = "no",
  }
  if setting then variables[name][setting] = "yes" end
end

local function cert(path)
  return { new = function() return path end }
end
local modules = {
  cjson = {},
  middleclass = function() return {} end,
  ["bunkerweb.plugin"] = {},
  ["bunkerweb.utils"] = {
    get_variable = function(k) return variables.global[k] end,
    has_variable = function(k, v)
      for _, scope in pairs(variables) do
        if scope[k] == v then return true end
      end
      return false
    end,
    get_multiple_variables = function(names)
      local result = {}
      for scope, values in pairs(variables) do
        result[scope] = {}
        for _, name in ipairs(names) do
          result[scope][name] = values[name]
        end
      end
      return result
    end,
    read_files = function(paths)
      local data = {}
      for _, path in ipairs(paths) do
        if not files[path] then return false, path .. " = missing" end
        data[#data + 1] = files[path]
      end
      return true, data
    end,
  },
  ["ngx.ssl"] = {
    parse_pem_cert = function(p) return p end,
    parse_pem_priv_key = function(p) return p end,
    server_name = function() return sni end,
    raw_server_addr = function() return nil end,
  },
  ["resty.openssl.x509"] = {
    new = function(pem)
      return {
        get_subject_alt_name = function() return nil end,
        get_not_before = function() return nil end,
        get_not_after = function() return nil end,
        check_private_key = function(_, key) return key == "KEY-OF-" .. pem end,
      }
    end,
  },
  ["resty.openssl.pkey"] = { new = function(pem) return pem end },
}
require = function(name)
  if not modules[name] then
    modules[name] = dofile(core .. "/" .. name:gsub("%.", "/") .. ".lua")
  end
  return modules[name]
end
ngx = { ERR = 4, WARN = 5, NOTICE = 6, INFO = 7 }
io.open = function(path)
  if files[path] then return { close = function() end } end
  return nil
end

local plugin = dofile(core .. "/" .. id .. "/" .. id .. ".lua")
plugin.logger = { log = function() end }
plugin.ret = function(_, ok, msg, status) return { ret = ok, msg = msg, status = status } end
plugin.internalstore = {
  set = function(_, k, v) store[k] = v return true end,
  get = function(_, k)
    if store[k] == nil then return nil, "not found" end
    return store[k], "success"
  end,
}

local base = "/var/cache/bunkerweb/" .. id .. "/"
local cert_name, key_name = "cert.pem", "key.pem"
if id == "letsencrypt" then
  base, cert_name, key_name = base .. "etc/live/", "fullchain.pem", "privkey.pem"
end
local function write(name, certificate, key)
  files[base .. name .. "/" .. cert_name] = certificate
  files[base .. name .. "/" .. key_name] = certificate and (key or "KEY-OF-" .. certificate)
end
local function served(name, phase)
  sni = name
  local ret = plugin[phase or "ssl_certificate"](plugin)
  assert(ret.ret, ret.msg)
  return ret.status and ret.status[1] or "none"
end
local function check(label, got, expected)
  assert(got == expected, label .. " : served " .. got .. " instead of " .. expected)
end
"""

SERVICES = r"""
write("a.test", "A1")
write("b.test", "B1")
assert(plugin:init().ret)
check("first load", served("a.test"), "A1")
check("first load", served("b.test"), "B1")

write("a.test", "A2")
assert(plugin:init().ret)
check("renewal", served("a.test"), "A2")

write("a.test", "A4")
if setting then
  variables["a.test"][setting] = "no"
else
  write("a.test", nil)
end
assert(plugin:init().ret)
check("removal", served("a.test"), "none")
check("removal", served("b.test"), "B1")
-- the service takes a certificate back
if setting then variables["a.test"][setting] = "yes" end

-- the certificate and the key read from disk are not of the same pair
write("a.test", "A3", "KEY-OF-A2")
assert(not plugin:init().ret, "a mismatched pair must fail init()")
check("mismatched pair", served("a.test"), "none")
check("mismatched pair", served("b.test"), "B1")
print("ok")
"""

WILDCARD = r"""
variables["a.test"] = nil
variables["b.test"] = nil
variables.global.SERVER_NAME = "app.example.com"
variables["app.example.com"] = {
  SERVER_NAME = "app.example.com",
  AUTO_LETS_ENCRYPT = "yes",
  LETS_ENCRYPT_CHALLENGE = "dns",
  LETS_ENCRYPT_DNS_PROVIDER = "cloudflare",
  USE_LETS_ENCRYPT_WILDCARD = "yes",
}
local items = modules["bunkerweb.utils"].get_multiple_variables
modules["bunkerweb.utils"].get_multiple_variables = function(names)
  if names[1] == "LETS_ENCRYPT_DNS_CREDENTIAL_ITEM" then return { ["app.example.com"] = {} } end
  return items(names)
end
plugin = dofile(core .. "/letsencrypt/letsencrypt.lua")
plugin.logger = { log = function() end }
plugin.ret = function(_, ok, msg, status) return { ret = ok, msg = msg, status = status } end
plugin.internalstore = {
  set = function(_, k, v) store[k] = v return true end,
  get = function(_, k)
    if store[k] == nil then return nil, "not found" end
    return store[k], "success"
  end,
}
write("example.com", "W1")
assert(plugin:init().ret)
check("wildcard", served("other.example.com"), "W1")
write("example.com", "W2")
assert(plugin:init().ret)
check("wildcard renewal", served("other.example.com"), "W2")
check("wildcard renewal", served("app.example.com"), "W2")
print("ok")
"""

DEFAULT_SERVER = r"""
variables["a.test"].USE_CUSTOM_SSL, variables["b.test"].USE_CUSTOM_SSL = "no", "no"
files[base .. "default-server/default-server-cert.pem"] = "D1"
files[base .. "default-server/default-server-key.pem"] = "KEY-OF-D1"
assert(plugin:init().ret)
check("override", served(nil, "ssl_certificate_default"), "D1")

files[base .. "default-server/default-server-key.pem"] = "KEY-OF-D0"
assert(not plugin:init().ret, "a mismatched pair must fail init()")
check("mismatched override", served(nil, "ssl_certificate_default"), "none")

files[base .. "default-server/default-server-cert.pem"] = nil
assert(plugin:init().ret)
check("removed override", served(nil, "ssl_certificate_default"), "none")
print("ok")
"""


def run(tmp_path, body: str, plugin: str) -> None:
    script = tmp_path / "reinit.lua"
    script.write_text(HARNESS + body, encoding="utf-8")
    result = subprocess.run([LUA, str(script), str(CORE), plugin], capture_output=True, text=True)
    assert result.returncode == 0 and result.stdout.strip() == "ok", result.stderr or result.stdout


@pytest.mark.skipif(LUA is None, reason="no stand-alone lua/luajit on PATH")
@pytest.mark.parametrize("plugin", ["certificates", "customcert", "letsencrypt", "selfsigned"])
def test_a_second_init_serves_what_is_on_disk(tmp_path, plugin):
    run(tmp_path, SERVICES, plugin)


@pytest.mark.skipif(LUA is None, reason="no stand-alone lua/luajit on PATH")
def test_a_renewed_wildcard_certificate_replaces_the_loaded_one(tmp_path):
    run(tmp_path, WILDCARD, "letsencrypt")


@pytest.mark.skipif(LUA is None, reason="no stand-alone lua/luajit on PATH")
def test_the_default_server_override_follows_the_files(tmp_path):
    run(tmp_path, DEFAULT_SERVER, "customcert")

"""Configuration-only changes must not depend on a request or change the rendered NGINX files."""

import subprocess

import jinja2
import pytest
from _lua_sec_helpers import CORE, HARNESS, LUA, requires_lua  # type: ignore


@requires_lua
@pytest.mark.parametrize(
    "plugin,keys",
    [
        ("headers", ["plugin_headers_custom_headers"]),
        ("securitytxt", ["plugin_securitytxt_security_policies"]),
        ("limit", ["plugin_limit_rules", "plugin_limit_global_rules"]),
    ],
)
def test_timer_replaces_old_worker_tables_even_when_last_rule_is_removed(plugin, keys):
    setup = """
PHASE = "timer"
package.loaded["resty.template"] = {}
package.loaded["bunkerweb.ratelimit"] = {}
package.loaded["bunkerweb.utils"].has_variable = function() return false end
for _, key in ipairs(keys) do STORE[key] = { obsolete = true } end
"""
    script = "local keys = {" + ", ".join(map(repr, keys)) + "}\n"
    script += HARNESS.replace("PLUGIN = dofile", setup + "PLUGIN = dofile").replace("__MODULE__", str(CORE / plugin / f"{plugin}.lua"))
    script += """
local instance = PLUGIN:new()
instance.is_request = false
instance.internalstore.set = function(_, key, value, ttl, worker)
    assert(worker and ttl == nil)
    STORE[key] = value
    return true
end
assert(instance:init().ret)
for _, key in ipairs(keys) do assert(next(STORE[key]) == nil, key) end
assert(type(PLUGIN.hot_apply) == "table")
"""
    result = subprocess.run([LUA, "-"], input=script, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr


def template(path):
    env = jinja2.Environment(lstrip_blocks=True, trim_blocks=True, keep_trailing_newline=True)
    return env.from_string((CORE / path).read_text())


def test_redirect_only_location_and_native_expressions_change_render():
    conf = template("redirect/confs/server-http/redirect.conf")
    rule = {"REDIRECT_FROM_2": "^/old/(.*)$", "REDIRECT_TO_2": "https://first.example"}
    initial = conf.render(all=rule)
    assert 'location ~ "^/old/(.*)$"' in initial
    rule.update(REDIRECT_TO_2="https://second.example", REDIRECT_TO_STATUS_CODE_2="308", REDIRECT_TO_REQUEST_URI_2="yes")
    assert conf.render(all=rule) == initial
    assert "return 308 https://second.example/$1$request_uri;" in conf.render(all={**rule, "REDIRECT_TO_2": "https://second.example/$1"})
    assert conf.render(all={**rule, "REDIRECT_FROM_2": "/other"}) != initial
    assert "location " not in conf.render(all={**rule, "REDIRECT_TO_2": ""})


def test_redirect_keeps_native_lookup_when_the_service_id_is_not_the_nginx_server_name():
    conf = template("redirect/confs/server-http/redirect.conf")
    rule = {"REDIRECT_TO": "https://first.example"}
    output = conf.render(all=rule, MULTISITE="yes", SERVER_NAME="alias.test site.test", NGINX_PREFIX="/etc/nginx/site.test/")
    assert "return 301 https://first.example;" in output


def test_redirect_keeps_original_target_for_noncanonical_suffix():
    conf = template("redirect/confs/server-http/redirect.conf")
    output = conf.render(all={"REDIRECT_TO_01": "https://first.example", "REDIRECT_TO_STATUS_CODE_1": "302"})
    assert "return 302 https://first.example;" in output


def test_clientcache_policy_changes_without_replacing_the_map():
    conf = template("clientcache/confs/http/client-cache.conf")
    conf.globals["is_custom_conf"] = lambda path: path.endswith("/server-http")
    initial = conf.render(CLIENT_CACHE_EXTENSIONS="css|js", CLIENT_CACHE_CONTROL="public")
    assert initial == conf.render(CLIENT_CACHE_EXTENSIONS="css|js", CLIENT_CACHE_CONTROL="no-store")
    assert "$cache_control" in initial


@pytest.mark.parametrize("context", ["http", "default-server-http"])
def test_clientcache_preserves_the_map_for_servers_without_the_set_phase(context):
    conf = template("clientcache/confs/http/client-cache.conf")
    conf.globals["is_custom_conf"] = lambda path: path == f"/etc/bunkerweb/configs/{context}"
    for policy in ("public", "no-store"):
        assert f'"{policy}"' in conf.render(CLIENT_CACHE_EXTENSIONS="css|js", CLIENT_CACHE_CONTROL=policy)


def test_a_service_named_global_keeps_native_directives():
    """The Lua table of that service is also the one of the global settings: one would answer for the other."""
    shared = {"SERVER_NAME": "site.test global", "REDIRECT_TO": "https://shared.example"}
    rule = {"REDIRECT_TO": "https://site.example"}
    output = template("redirect/confs/server-http/redirect.conf").render(
        all=rule, MULTISITE="yes", SERVER_NAME="site.test", NGINX_PREFIX="/etc/nginx/site.test/", global_config=shared
    )
    assert "return 301 https://site.example;" in output

    conf = template("clientcache/confs/http/client-cache.conf")
    settings = {"CLIENT_CACHE_CONTROL": "public, max-age=15552000", "is_custom_conf": lambda _: False}
    assert 'default "public, max-age=15552000";' in conf.render(MULTISITE="yes", SERVER_NAME="site.test global", **settings)
    assert 'default "";' in conf.render(MULTISITE="yes", SERVER_NAME="site.test global.test", **settings)


@requires_lua
def test_clientcache_leaves_a_policy_the_map_already_holds():
    script = HARNESS.replace("__MODULE__", str(CORE / "clientcache" / "clientcache.lua"))
    script += """
package.loaded["bunkerweb.utils"].get_variable = function() return "private" end
local instance = PLUGIN:new()
ngx.var = { bw_client_cache_control = "public" }
assert(instance:set().ret)
assert(ngx.var.bw_client_cache_control == "public", ngx.var.bw_client_cache_control)
ngx.var = { bw_client_cache_control = "" }
assert(instance:set().ret)
assert(ngx.var.bw_client_cache_control == "private", ngx.var.bw_client_cache_control)
"""
    result = subprocess.run([LUA, "-"], input=script, capture_output=True, text=True)
    assert result.returncode == 0, result.stdout + result.stderr

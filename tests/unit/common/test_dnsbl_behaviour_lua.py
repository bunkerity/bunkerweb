"""Behaviour of ``src/common/core/dnsbl/dnsbl.lua``, the real file run under plain Lua.

Covers what an operator relies on: the disabled path, the non-global shortcut, a listed client being
denied, a clean client passing, a resolver failure never denying, the ignore list and the 24h cache.
The resolver boundary (``resty.dns.resolver``, ``utils.get_ips`` and the light threads) is stubbed
in ``tests/unit/common/_lua_state_helpers.py``: a query name maps to the A records the test hands
back, and threads run to completion when they are spawned.
"""

import json
import re

import pytest
from _lua_state_helpers import CORE, LUA, ROOT, build_script, last_json, module_path, run_lua, run_plugin, to_lua  # type: ignore

pytestmark = pytest.mark.skipif(LUA is None, reason="no lua interpreter on PATH")

MODULE = module_path("DNSBL", CORE / "dnsbl" / "dnsbl.lua")
SERVER = "www.example.com"
# the client 1.2.3.4 is looked up as 4.3.2.1.<server>
Q = "4.3.2.1."


UTILS = ROOT / "src/bw/lua/bunkerweb/utils.lua"
DNS_HELPERS = ("dns_failure_ttl", "get_dns_failure", "remember_dns_failure", "remember_dns_partial")


def real_dns_setup(resolver_lua):
    """The shipped ``get_ips`` and its failure-memory helpers, with the resolver, cachestore and dns_failures dict stubbed.

    ``resolver_lua`` is the body of ``query``: it receives ``name`` and returns what the resolver would.
    ``CLOCK`` drives the dict expiry; ``DICT_ENTRIES`` shows what was remembered; ``DNS_CACHE`` is the DNS cachestore
    (apart from ``CACHE``, the plugin's own verdict cache).
    """
    text = UTILS.read_text()
    blocks = []
    for signature in [f"local function {name}(" for name in DNS_HELPERS] + ["utils.get_ips = function"]:
        match = re.search(rf"^{re.escape(signature)}.*?^end$", text, re.M | re.S)
        assert match, signature
        blocks.append(match.group(0))
    return (
        """
CLOCK, DICT_ENTRIES, DNS_CACHE, FAILURE_TTL = 0, {}, {}, nil
do
    local utils = require 'bunkerweb.utils'
    local resolver = require 'resty.dns.resolver'
    local encode, decode, ERR, INFO = json.encode, json.decode, ngx.ERR, ngx.INFO
    local logger = {log = function(_, level, msg) LOGS[#LOGS + 1] = {level, msg} end}
    local dns_failures = {
        get = function(_, key)
            local entry = DICT_ENTRIES[key]
            if entry and entry.expires > CLOCK then return entry.value end
        end,
        add = function(_, key, value, ttl)
            local entry = DICT_ENTRIES[key]
            if entry and entry.expires > CLOCK then return false, 'exists' end
            DICT_ENTRIES[key] = {value = value, ttl = ttl, expires = CLOCK + ttl}
            return true
        end,
        set = function(_, key, value, ttl)
            DICT_ENTRIES[key] = {value = value, ttl = ttl, expires = CLOCK + ttl}
            return true
        end,
    }
    utils.get_resolvers = function() return {'127.0.0.1'} end
    utils.get_variable = function(name)
        if name == 'DNS_FAILURE_CACHE_TIME' and FAILURE_TTL then return FAILURE_TTL, 'success' end
        return nil, 'not found'
    end
    utils.new_cachestore = function()
        return {
            get = function(_, key) return true, DNS_CACHE[key] end,
            set = function(_, key, value) DNS_CACHE[key] = value; return true end,
        }
    end
    resolver.new = function()
        return {TYPE_A = 1, TYPE_AAAA = 28, query = function(_, name)
            DNS_QUERIES[#DNS_QUERIES + 1] = name
"""
        + resolver_lua
        + """
        end}
    end
"""
        + "\n".join(blocks)
        + "\nutils.get_dns_failure_ttl = dns_failure_ttl"
        + "\nend\n"
    )


def real_script(setup, body):
    return build_script(MODULE, body).replace("PLUGIN = dofile(", setup + "PLUGIN = dofile(", 1)


def variables(**overrides):
    return {"USE_DNSBL": "yes", "DNSBL_LIST": "bl.example.org", "DNSBL_IGNORE_IP": "", **overrides}


def access(*, extra_variables=None, ctx=None, cache=None, dns=None, stored=None, setup="", method="access"):
    body = f"""
VARIABLES = {to_lua(variables(**(extra_variables or {})))}
STORE["plugin_dnsbl_lists_{SERVER}"] = {to_lua(stored or {"IGNORE_IP": []})}
CACHE = {to_lua(cache or {})}
DNS = {to_lua(dns or {})}
{setup}
local result = new_plugin(PLUGIN, {to_lua({"ip_is_global": True, **(ctx or {})})}):{method}()
local out = summary(result)
out.metrics, out.cache, out.queries, out.ttl = METRICS, CACHE, DNS_QUERIES, CACHE_TTL
out.killed = KILLED and #KILLED or 0
local errors = {{}}
for _, entry in ipairs(LOGS) do if entry[1] == "ERR" then errors[#errors + 1] = entry[2] end end
out.errors = errors
emit(out)
"""
    out = {"status": None, "data": None, "ttl": None, **run_plugin(MODULE, body)}
    out["queries"], out["errors"] = out["queries"] or [], out["errors"] or []
    return out


@pytest.mark.parametrize("method", ["access", "preread"])
def test_real_setting_context_selects_service_list_and_inherits_global(method):
    from test_bw_plugin_lua import run

    settings = json.loads((CORE / "dnsbl/plugin.json").read_text())["settings"]
    values = {
        "global": {"MULTISITE": "yes", **variables(DNSBL_LIST="global.bl")},
        "api.example.com": {"DNSBL_LIST": "partner.bl"},
        "www.example.com": {},
    }
    for server, expected in (("api.example.com", "partner.bl"), ("www.example.com", "global.bl")):
        # Real base-plugin initialization chooses the list before DNSBL's request hook uses it.
        selected = run("emit(new().variables.DNSBL_LIST)", settings=settings, variables=values, SERVER_NAME=server, phase=method)
        assert selected == expected
        out = access(extra_variables={"DNSBL_LIST": selected}, ctx={"server_name": server}, dns={Q + expected: ["127.0.0.2"]}, method=method)
        assert out["queries"] == [Q + expected]
        assert out["status"] == 403
        assert out["cache"] == {f"plugin_dnsbl_{server}1.2.3.4": expected}


def test_startup_keeps_global_probe_list_despite_service_overrides():
    from test_bw_plugin_lua import run

    settings = json.loads((CORE / "dnsbl/plugin.json").read_text())["settings"]
    selected = run(
        "emit(new().variables.DNSBL_LIST)",
        settings=settings,
        variables={"global": {"MULTISITE": "yes", **variables(DNSBL_LIST="global.bl")}, "api.example.com": {"DNSBL_LIST": "partner.bl"}},
        SERVER_NAME="api.example.com",
        phase="init_worker",
    )
    out = TestInitWorker()._init_worker({"2.0.0.127.global.bl": ["127.0.0.2"]}, extra_variables={"DNSBL_LIST": selected})
    assert out["queries"] == ["2.0.0.127.global.bl"]


class TestDisabledPath:
    def test_a_service_without_dnsbl_is_not_checked(self):
        out = access(extra_variables={"USE_DNSBL": "no"}, dns={Q + "bl.example.org": ["127.0.0.2"]})
        assert (out["ret"], out["msg"], out["status"], out["queries"]) == (True, "dnsbl not activated", None, [])

    def test_an_empty_dnsbl_list_is_not_checked(self):
        out = access(extra_variables={"DNSBL_LIST": ""})
        assert (out["msg"], out["status"], out["queries"]) == ("dnsbl list is empty", None, [])

    def test_a_non_global_client_never_reaches_a_lookup(self):
        out = access(ctx={"ip_is_global": False}, dns={Q + "bl.example.org": ["127.0.0.2"]})
        assert (out["msg"], out["status"], out["queries"]) == ("client IP is not global, skipping DNSBL check", None, [])


class TestListedAndClean:
    def test_a_listed_client_is_denied_with_the_deny_status_and_the_list_name(self):
        out = access(dns={Q + "bl.example.org": ["127.0.0.2"]}, setup="DENY_STATUS = 444")
        assert out["status"] == 444
        assert out["msg"] == "IP is blacklisted by bl.example.org"
        assert out["data"] == {"id": "dnsbl", "dnsbl": "bl.example.org"}
        assert out["queries"] == [Q + "bl.example.org"]

    def test_the_listing_is_cached_for_a_day(self):
        out = access(dns={Q + "bl.example.org": ["127.0.0.2"]})
        assert out["cache"] == {f"plugin_dnsbl_{SERVER}1.2.3.4": "bl.example.org"}
        assert out["ttl"] == 86400

    def test_a_clean_client_passes_and_the_verdict_is_cached(self):
        out = access(dns={Q + "bl.example.org": []})
        assert (out["ret"], out["msg"], out["status"]) == (True, "IP is not in DNSBL", None)
        assert out["cache"] == {f"plugin_dnsbl_{SERVER}1.2.3.4": "ok"}

    def test_an_answer_outside_127_0_0_x_does_not_count_as_a_listing(self):
        # DNSBL providers answer 127.0.0.x for a hit; anything else (a wildcard or sinkhole answer) is not one
        out = access(dns={Q + "bl.example.org": ["192.0.2.55"]})
        assert (out["msg"], out["status"]) == ("IP is not in DNSBL", None)

    def test_a_listing_on_the_second_server_denies(self):
        out = access(
            extra_variables={"DNSBL_LIST": "a.bl b.bl"},
            dns={Q + "a.bl": [], Q + "b.bl": ["127.0.0.4"]},
        )
        assert (out["status"], out["msg"]) == (403, "IP is blacklisted by b.bl")

    def test_the_first_denial_of_an_ip_is_counted_like_a_cached_one(self):
        out = access(dns={Q + "bl.example.org": ["127.0.0.2"]})
        assert out["metrics"] == {"failed_dnsbl": 1}

    def test_the_other_lookups_are_killed_once_a_server_reports_the_ip(self):
        out = access(
            extra_variables={"DNSBL_LIST": "a.bl b.bl"},
            dns={Q + "a.bl": ["127.0.0.2"], Q + "b.bl": []},
        )
        assert out["status"] == 403
        assert out["killed"] == 1


class TestResolverFailure:
    @pytest.mark.parametrize("errcode", [2, 5])
    def test_real_get_ips_rcode_outage_is_remembered_and_denies_after_the_ttl(self, errcode):
        setup = real_dns_setup(f"""
            if not RECOVERED then return {{errcode = {errcode}, errstr = 'resolver failure'}} end
            return {{{{address = '127.0.0.2'}}}}
""")
        body = f"""
VARIABLES = {to_lua(variables())}
STORE['plugin_dnsbl_lists_{SERVER}'] = {{IGNORE_IP = {{}}}}
local first = summary(new_plugin(PLUGIN, {{ip_is_global = true}}):access())
local first_cache = json.encode(CACHE)
RECOVERED = true
local inside = summary(new_plugin(PLUGIN, {{ip_is_global = true}}):access())
local inside_queries = #DNS_QUERIES
CLOCK = 61
local second = summary(new_plugin(PLUGIN, {{ip_is_global = true}}):access())
emit({{first = first, first_cache = json.decode(first_cache), inside = inside, inside_queries = inside_queries, second = second,
    cache = CACHE, dns_cache = DNS_CACHE, queries = DNS_QUERIES, logs = LOGS}})
"""
        out = last_json(run_lua(real_script(setup, body)))
        assert out["second"].get("status") == 403, out
        assert out["second"]["msg"] == "IP is blacklisted by bl.example.org"
        assert out["first_cache"] == {}
        assert out["first"]["ret"] is True
        assert "status" not in out["first"]
        # inside the TTL the failure is remembered: no query, and the recovered provider is not consulted yet
        assert out["inside"]["ret"] is True and "status" not in out["inside"]
        assert out["inside_queries"] == 1
        assert list(out["dns_cache"]) == ["dns_4_4.3.2.1.bl.example.org"], "only the recovered answer reaches the DNS cache"
        assert out["queries"] == [Q + "bl.example.org"] * 2
        assert out["cache"][f"plugin_dnsbl_{SERVER}1.2.3.4"] == "bl.example.org"
        assert ["ERR", 'error while sending DNS request to bl.example.org : {} {"A":"resolver failure"}'] in out["logs"]
        # the remembered failure is a notice, not an error
        assert ["INFO", 'error while sending DNS request to bl.example.org : {} {"A":"resolver failure"}'] in out["logs"]

    def test_real_get_ips_timeout_never_caches_dns_or_clean_verdict(self):
        setup = real_dns_setup("            return nil, 'timeout'\n")
        body = f"""
VARIABLES = {to_lua(variables())}
STORE['plugin_dnsbl_lists_{SERVER}'] = {{IGNORE_IP = {{}}}}
local result = new_plugin(PLUGIN, {{ip_is_global = true}}):access()
local second = new_plugin(PLUGIN, {{ip_is_global = true}}):access()
emit({{ret = result.ret, status = result.status, second_ret = second.ret,
    cache = CACHE, dns_cache = DNS_CACHE, queries = DNS_QUERIES, logs = LOGS}})
"""
        out = last_json(run_lua(real_script(setup, body)))
        assert out["cache"] == {} and out["dns_cache"] == {}, out
        assert (out["ret"], out["second_ret"]) == (True, True)
        assert "status" not in out
        # one query in total: the second request reads the remembered failure
        assert out["queries"] == [Q + "bl.example.org"]
        assert ["ERR", 'error while sending DNS request to bl.example.org : {"A":"timeout"} {}'] in out["logs"]
        assert ["INFO", 'error while sending DNS request to bl.example.org : {"A":"timeout"} {}'] in out["logs"]
        assert len([entry for entry in out["logs"] if entry[0] == "ERR" and "sending DNS request" in entry[1]]) == 1

    def test_a_remembered_failure_near_its_expiry_does_not_hide_the_recovered_provider(self):
        # a.bl is down, b.bl is clean. A second service of the same IP reads a.bl's remembered failure just before it
        # expires: it must not write a fresh 60 s clean verdict, or a.bl's recovery stays hidden for another minute.
        setup = real_dns_setup("""
            if name:find('a.bl', 1, true) then
                if A_RECOVERED then return {{address = '127.0.0.2'}} end
                return nil, 'timeout'
            end
            return {}
""")
        body = f"""
VARIABLES = {to_lua(variables(DNSBL_LIST="a.bl b.bl"))}
STORE['plugin_dnsbl_lists_{SERVER}'] = {{IGNORE_IP = {{}}}}
local first = summary(new_plugin(PLUGIN, {{ip_is_global = true}}):access())
local first_cache, first_ttl = json.encode(CACHE), CACHE_TTL
CACHE = {{}}  -- another service of the same IP: no verdict of its own yet
CLOCK = 59
CACHE_TTL = nil
local near_expiry = summary(new_plugin(PLUGIN, {{ip_is_global = true}}):access())
local near_cache = json.encode(CACHE)
A_RECOVERED = true
CLOCK = 61
local after = summary(new_plugin(PLUGIN, {{ip_is_global = true}}):access())
emit({{first = first, first_cache = json.decode(first_cache), first_ttl = first_ttl, near_expiry = near_expiry,
    near_cache = json.decode(near_cache), after = after, queries = DNS_QUERIES}})
"""
        out = last_json(run_lua(real_script(setup, body)))
        # first request: unchanged behaviour, the clean verdict lives a minute
        assert out["first_cache"] == {f"plugin_dnsbl_{SERVER}1.2.3.4": "ok"} and out["first_ttl"] == 60
        # near expiry: a.bl is remembered, b.bl is clean, and no verdict is written
        assert out["near_expiry"]["ret"] is True and "status" not in out["near_expiry"]
        assert out["near_cache"] == {}
        # after the expiry the recovered provider is queried and the listed IP is denied
        assert out["after"].get("status") == 403 and out["after"]["msg"] == "IP is blacklisted by a.bl"
        assert Q + "a.bl" in out["queries"][-2:]

    @pytest.mark.parametrize(("setting", "ttl"), [(5, 5), (300, 60), (None, 60)], ids=["short", "long", "unset"])
    def test_the_partial_outage_verdict_lives_as_long_as_the_failure_memory_at_most(self, setting, ttl):
        # a.bl fails, b.bl is clean: the clean verdict is bounded by DNS_FAILURE_CACHE_TIME when that is under a minute
        setup = real_dns_setup("""
            if name:find('a.bl', 1, true) then return nil, 'timeout' end
            return {}
""") + f"FAILURE_TTL = {to_lua(setting)}\n"
        body = f"""
VARIABLES = {to_lua(variables(DNSBL_LIST="a.bl b.bl"))}
STORE['plugin_dnsbl_lists_{SERVER}'] = {{IGNORE_IP = {{}}}}
local result = summary(new_plugin(PLUGIN, {{ip_is_global = true}}):access())
emit({{ret = result.ret, cache = CACHE, ttl = CACHE_TTL}})
"""
        out = last_json(run_lua(real_script(setup, body)))
        assert out["ret"] is True
        assert out["cache"] == {f"plugin_dnsbl_{SERVER}1.2.3.4": "ok"}
        assert out["ttl"] == ttl

    def test_a_resolver_failure_never_denies_and_is_logged(self):
        out = access()  # no DNS record at all: the stub reports a lookup failure
        assert (out["ret"], out["status"]) == (True, None)
        assert out["errors"] == [f"error while sending DNS request to bl.example.org : dns failure for {Q}bl.example.org"]
        assert out["cache"] == {}

    def test_one_clean_answer_during_a_partial_outage_is_cached_for_a_minute(self):
        out = access(
            extra_variables={"DNSBL_LIST": "a.bl b.bl"},
            dns={Q + "b.bl": []},
        )
        assert (out["ret"], out["status"]) == (True, None)
        assert out["errors"] == [f"error while sending DNS request to a.bl : dns failure for {Q}a.bl"]
        assert out["cache"] == {f"plugin_dnsbl_{SERVER}1.2.3.4": "ok"}
        assert out["ttl"] == 60

    def test_a_clean_verdict_from_every_server_is_cached_for_a_day(self):
        out = access(
            extra_variables={"DNSBL_LIST": "a.bl b.bl"},
            dns={Q + "a.bl": [], Q + "b.bl": []},
        )
        assert (out["ret"], out["status"]) == (True, None)
        assert out["cache"] == {f"plugin_dnsbl_{SERVER}1.2.3.4": "ok"}
        assert out["ttl"] == 86400

    def test_a_listing_is_denied_even_when_the_cache_write_fails(self):
        out = access(dns={Q + "bl.example.org": ["127.0.0.2"]}, setup='CACHE_SET_ERROR = "no memory"')
        assert (out["ret"], out["status"], out["msg"]) == (True, 403, "IP is blacklisted by bl.example.org")
        assert out["data"] == {"id": "dnsbl", "dnsbl": "bl.example.org"}
        assert out["metrics"] == {"failed_dnsbl": 1}
        assert "error while adding element to cache : no memory" in out["errors"]

    def test_a_clean_verdict_that_cannot_be_cached_is_reported_without_denying(self):
        out = access(dns={Q + "bl.example.org": []}, setup='CACHE_SET_ERROR = "no memory"')
        assert (out["ret"], out["status"]) == (False, None)

    def test_one_failing_server_does_not_hide_a_listing_on_another(self):
        out = access(
            extra_variables={"DNSBL_LIST": "a.bl b.bl"},
            dns={Q + "b.bl": ["127.0.0.2"]},  # a.bl: lookup failure
        )
        assert (out["status"], out["msg"]) == (403, "IP is blacklisted by b.bl")
        assert out["errors"] == [f"error while sending DNS request to a.bl : dns failure for {Q}a.bl"]

    def test_a_thread_error_is_reported_without_denying_or_caching(self):
        out = access(dns={Q + "bl.example.org": ["127.0.0.2"]}, setup='WAIT_ERROR = "thread died"')
        assert (out["ret"], out["msg"], out["status"]) == (False, "error while waiting thread : thread died", None)
        assert out["cache"] == {}

    def test_a_cache_backend_error_is_reported_without_denying(self):
        out = access(dns={Q + "bl.example.org": ["127.0.0.2"]}, setup='CACHE_ERROR = "cache down"')
        assert (out["ret"], out["msg"], out["status"]) == (False, "error while checking cache : cache down", None)
        assert out["queries"] == []


class TestCache:
    def test_a_cached_listing_is_denied_and_counted_without_a_lookup(self):
        out = access(cache={f"plugin_dnsbl_{SERVER}1.2.3.4": "bl.example.org"})
        assert out["status"] == 403
        assert out["msg"] == "client IP 1.2.3.4 is in DNSBL cache (server = bl.example.org)"
        assert out["data"] == {"id": "dnsbl", "dnsbl": "bl.example.org"}
        assert out["metrics"] == {"failed_dnsbl": 1}
        assert out["queries"] == []

    def test_a_cached_clean_verdict_passes_without_a_lookup(self):
        out = access(cache={f"plugin_dnsbl_{SERVER}1.2.3.4": "ok"}, dns={Q + "bl.example.org": ["127.0.0.2"]})
        assert (out["status"], out["msg"], out["queries"]) == (
            None,
            "client IP 1.2.3.4 is in DNSBL cache (not blacklisted)",
            [],
        )


class TestIgnoreList:
    def test_an_ignored_network_skips_the_lookup_and_is_cached_as_clean(self):
        out = access(stored={"IGNORE_IP": ["1.2.3.0/24"]}, dns={Q + "bl.example.org": ["127.0.0.2"]})
        assert (out["status"], out["msg"]) == (None, "client IP 1.2.3.4 is ignored for DNSBL checks")
        assert out["queries"] == []
        assert out["cache"] == {f"plugin_dnsbl_{SERVER}1.2.3.4": "ok"}

    def test_an_address_outside_the_ignored_network_is_still_checked(self):
        out = access(stored={"IGNORE_IP": ["10.0.0.0/8"]}, dns={Q + "bl.example.org": ["127.0.0.2"]})
        assert out["status"] == 403

    def test_the_service_variable_is_merged_with_the_stored_ignore_list(self):
        out = access(
            extra_variables={"DNSBL_IGNORE_IP": "1.2.3.4"},
            stored={"IGNORE_IP": ["10.0.0.0/8"]},
            dns={Q + "bl.example.org": ["127.0.0.2"]},
        )
        assert (out["status"], out["queries"]) == (None, [])


class TestStream:
    def test_preread_applies_the_same_decision_as_access(self):
        out = access(dns={Q + "bl.example.org": ["127.0.0.2"]}, method="preread")
        assert (out["status"], out["data"]) == (403, {"id": "dnsbl", "dnsbl": "bl.example.org"})


class TestInitWorker:
    def _init_worker(self, dns, *, extra_variables=None, setup=""):
        body = f"""
VARIABLES = {to_lua(variables(**(extra_variables or {})))}
DNS = {to_lua(dns)}
PHASE = "init_worker"
IS_REQUEST = false
{setup}
local result = new_plugin(PLUGIN):init_worker()
emit({{ ret = result.ret, msg = result.msg, logs = LOGS, queries = DNS_QUERIES }})
"""
        out = run_plugin(MODULE, body)
        out["queries"] = out["queries"] or []
        return out

    def test_the_probe_address_is_resolved_against_every_configured_server(self):
        out = self._init_worker({"2.0.0.127.bl.example.org": ["127.0.0.2"]})
        assert (out["ret"], out["msg"]) == (True, "success")
        assert out["queries"] == ["2.0.0.127.bl.example.org"]
        assert ["NOTICE", "dnsbl check for bl.example.org is successful"] in out["logs"]

    def test_a_server_that_does_not_list_the_probe_address_is_reported_as_failing(self):
        out = self._init_worker({"2.0.0.127.bl.example.org": []})
        assert ["ERR", "dnsbl check for bl.example.org failed"] in out["logs"]

    def test_a_resolver_failure_is_reported(self):
        out = self._init_worker({})
        assert ["ERR", "error while sending DNS request to bl.example.org : dns failure for 2.0.0.127.bl.example.org"] in out["logs"]

    def test_a_remembered_probe_failure_is_logged_at_info(self):
        setup = real_dns_setup("            return nil, 'timeout'\n")
        body = f"""
VARIABLES = {to_lua(variables())}
PHASE = "init_worker"
IS_REQUEST = false
new_plugin(PLUGIN):init_worker()
new_plugin(PLUGIN):init_worker()
emit({{logs = LOGS, queries = DNS_QUERIES}})
"""
        out = last_json(run_lua(real_script(setup, body)))
        message = "error while sending DNS request to bl.example.org : "
        levels = [level for level, msg in out["logs"] if msg.startswith(message)]
        assert levels == ["ERR", "INFO"]
        assert out["queries"] == ["2.0.0.127.bl.example.org"]

    def test_nothing_runs_when_no_service_uses_dnsbl(self):
        out = self._init_worker({}, setup="HAS_VARIABLE = false")
        assert (out["ret"], out["msg"], out["queries"]) == (True, "no service uses DNSBL, skipping init_worker", [])

    def test_nothing_runs_while_loading(self):
        out = self._init_worker({}, setup="IS_LOADING = true")
        assert (out["ret"], out["msg"]) == (False, "BW is loading")


class TestInit:
    def _init(self, tmp_path, *, server_name: str | None = SERVER, files=None, setup=""):
        for name, lines in (files or {}).items():
            path = tmp_path / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        body = f"""
VARIABLES = {to_lua({"USE_DNSBL": "yes"})}
PHASE = "init"
IS_REQUEST = false
SERVER_NAME = {to_lua(server_name)}
{setup}
local result = new_plugin(PLUGIN):init()
emit({{ ret = result.ret, msg = result.msg, store = STORE }})
"""
        return run_plugin(MODULE, body, fs_root=tmp_path)

    def test_init_loads_each_service_ignore_list_into_its_own_internalstore_key(self, tmp_path):
        out = self._init(
            tmp_path,
            server_name="a.example b.example",
            files={"dnsbl/a.example/IGNORE_IP.list": ["10.0.0.0/8", "", "10.0.0.0/8", "192.168.0.1"]},
        )
        assert out["ret"] is True
        assert out["store"]["plugin_dnsbl_lists_a.example"]["IGNORE_IP"] == ["10.0.0.0/8", "192.168.0.1"]
        assert not out["store"]["plugin_dnsbl_lists_b.example"]["IGNORE_IP"]

    def test_init_publishes_the_ignore_header_rules(self, tmp_path):
        out = self._init(tmp_path)
        assert out["store"]["plugin_dnsbl_header_rules"] == {"name": "DNSBL_IGNORE_HEADER"}

    def test_init_is_skipped_when_no_service_uses_dnsbl(self, tmp_path):
        out = self._init(tmp_path, setup="HAS_VARIABLE = false")
        assert (out["ret"], out["msg"], out["store"]) == (True, "init not needed", {})

    def test_init_fails_when_server_name_cannot_be_read(self, tmp_path):
        out = self._init(tmp_path, server_name=None)
        assert (out["ret"], out["msg"]) == (False, "can't get SERVER_NAME variable : no such variable")

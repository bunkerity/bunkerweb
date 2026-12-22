"""Country verdicts belong to one service and client address."""

from _lua_sec_helpers import requires_lua, run


@requires_lua
def test_country_cache_isolates_services_with_colliding_names_and_addresses():
    out = run(
        "country",
        """
VARIABLES = { WHITELIST_COUNTRY = "FR", BLACKLIST_COUNTRY = "" }
local a = PLUGIN:new(ctx({ server_name = "a", remote_addr = "12.3.4.5", ip_is_global = true, country = "FR" }))
VARIABLES = { WHITELIST_COUNTRY = "", BLACKLIST_COUNTRY = "FR" }
local b = PLUGIN:new(ctx({ server_name = "a1", remote_addr = "2.3.4.5", ip_is_global = true, country = "FR" }))
emit("allowed", a:access().status)
emit("blocked", b:access().status)
emit("cached_allow", a:access().msg)
emit("cached_deny", b:access().msg)
""",
    )
    assert out["allowed"] == "nil"
    assert out["blocked"] == "403"
    assert "in country cache (not blacklisted" in out["cached_allow"]
    assert "in country cache (blacklisted" in out["cached_deny"]

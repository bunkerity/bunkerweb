"""ModSecurity rules applied without a reload: the real `modsec` and `hotapply` modules over a stand-in rule tree, with a
fake of the C module's `bw_modsec_*` interface that records what it is asked."""

import os

import pytest

from test_hotapply import NEW, needs_lua, run

# nginx/www loads rules.conf.modsec; it includes the custom modsec configs, a CRS plugin and the image's CRS.
SETUP = r"""
local T = TMP .. "/tree/"
assert(os.execute("mkdir -p " .. T .. "nginx/www/server-http " .. T .. "nginx/www/modsec " .. T .. "configs/modsec/www "
    .. T .. "configs/modsec-crs " .. T .. "cache/modsecurity/crs/plugins/wp"))
local ROOT = T .. "nginx/www/server-http/modsecurity-rules.conf.modsec"
local function file(path, text)
    local handle = assert(io.open(T .. path, "w"))
    handle:write(text)
    handle:close()
end
file("nginx/www/server-http/modsecurity.conf", "modsecurity on;\n# modsecurity_rules_file /nowhere;\nmodsecurity_rules_file " .. ROOT .. ";\n")
file("nginx/www/server-http/modsecurity-rules.conf.modsec",
    "SecRuleEngine On\ninclude " .. TMP .. "/tree/image/crs/*.conf\n  Include " .. T .. "configs/modsec/*.conf\n"
    .. "include " .. T .. "cache/modsecurity/crs/plugins/wp/wp-before.conf\n")
file("cache/modsecurity/crs/plugins/wp/wp-before.conf", "SecRule ARGS \"@pmFromFile words.data\" \"id:1,deny\"\n")
file("cache/modsecurity/crs/plugins/wp/words.data", "one\n")

local calls, pending, live, step_error, blocks = {}, 1, 0, nil, 3
local modsec = require "bunkerweb.modsec"
local function note(name) calls[#calls + 1] = name end
modsec.C = {
    bw_modsec_swap_version = function() return 1 end,
    bw_modsec_stage_begin = function() return 0 end,
    bw_modsec_stage_file = function(path) note("file " .. path:sub(#T + 1)) return blocks end,
    bw_modsec_stage_pending = function() return pending end,
    bw_modsec_stage_step = function(err)
        note("step")
        if step_error then err[0] = step_error return -1 end
        return 0
    end,
    bw_modsec_stage_commit = function() note("commit") end,
    bw_modsec_stage_abort = function() note("abort") end,
    bw_modsec_live_sets = function() return live end,
    bw_modsec_refuse = function(on) note("refuse " .. on) end,
}
local function seen() local text = table.concat(calls, ","); calls = {} return text end
local FILE = "file nginx/www/server-http/modsecurity-rules.conf.modsec"
local function affected(changed)
    local files, list = {}, {}
    for line in io.popen("find " .. T .. " -type f"):lines() do files[line] = "x" end
    for _, path in ipairs(changed) do list[#list + 1] = T .. path end
    local roots, why = modsec.affected(list, files, { TMP .. "/tree" }, function() end)
    return roots and #roots, why
end
"""


def rules(tmp_path, body):
    run(tmp_path, SETUP + body)


@needs_lua
@pytest.mark.parametrize(
    "path, marked",
    [
        ("configs/modsec/deny.conf", 1),  # added to, changed in or removed from an included folder
        ("configs/modsec/www/deny.conf", 0),  # the glob of one folder does not reach into another
        ("configs/modsec-crs/exclude.conf", 0),  # no rules file includes it
        ("cache/modsecurity/crs/plugins/wp/words.data", 1),
        ("cache/modsecurity/crs/plugins/wp/script.lua", 1),  # a downloaded plugin is one thing
        ("cache/modsecurity/crs/plugins/other/other-before.conf", 0),
        ("nginx/www/server-http/modsecurity-rules.conf.modsec", 1),
    ],
)
def test_a_changed_file_marks_the_rules_files_that_include_it(tmp_path, path, marked):
    rules(tmp_path, f'assert(affected({{ "{path}" }}) == {marked}, tostring(affected({{ "{path}" }})))')


# Read in ways modsec.lua does not follow (an exec action, a file name on a continuation line) or not read at all: nothing
# says that no loaded rule holds the old content.
@needs_lua
@pytest.mark.parametrize("line", ['SecRule ARGS "@rx x" "id:9,phase:2,pass,exec:{}"', 'SecRule ARGS "@pmFromFile \\\n  {}" "id:9,deny"', ""])
@pytest.mark.parametrize("path", ["configs/modsec/check.lua", "configs/modsec-crs/words.data", "cache/modsecurity/crs/plugins/other/words.data"])
def test_a_file_that_is_not_a_conf_and_marks_nothing_is_reloaded(tmp_path, path, line):
    rules(
        tmp_path,
        f"""
assert(os.execute("mkdir -p " .. T .. "cache/modsecurity/crs/plugins/other"))
file("{path}", "x")
file("configs/modsec/a.conf", ([==[{line}]==]):gsub("{{}}", T .. "{path}") .. "\\n")
local n, why = affected({{ "{path}" }})
assert(not n and why:find(T .. "{path}", 1, true), tostring(n) .. " " .. tostring(why))
""",
    )


@needs_lua
def test_a_data_file_named_by_a_rule_marks_its_rules_file(tmp_path):
    rules(
        tmp_path,
        """
file("configs/modsec/list.conf", "SecRule REMOTE_ADDR \\"@ipMatchFromFile " .. T .. "cache/blacklist/ip.list\\" \\"id:2,deny\\"")
assert(affected({ "cache/blacklist/ip.list" }) == 1)
""",
    )


@needs_lua
@pytest.mark.parametrize(
    "name, text, reason",
    [
        ("nginx/www/server-http/custom.conf", '"include " .. T .. "configs/modsec/*.conf;"', "included by NGINX itself"),
        ("nginx/www/server-http/custom.conf", '"modsecurity_rules \'Include " .. T .. "configs/modsec/deny.conf\';"', "inline rules"),
        ("nginx/www/server-http/custom.conf", '"modsecurity_rules_file rules.conf;"', "relative path"),
        ("nginx/www/server-http/custom.conf", '"include /opt/extra/*.conf;"', "can't tell what NGINX includes"),
        ("configs/modsec/deep.conf", '"Include " .. T .. "configs/*/deny.conf"', "can't tell what"),
        ("configs/modsec/out.conf", '"Include /opt/rules/*.conf"', "can't tell what"),
    ],
)
def test_what_cannot_be_told_apart_is_reloaded(tmp_path, name, text, reason):
    rules(
        tmp_path,
        f'file("{name}", {text})\nlocal n, why = affected({{ "configs/modsec/deny.conf" }})\nassert(not n and why:find("{reason}", 1, true), tostring(why))',
    )


@needs_lua
def test_a_rules_file_named_by_an_included_file_of_another_name_is_found(tmp_path):
    rules(
        tmp_path,
        """
file("extra.inc", "location /x { modsecurity_rules_file " .. T .. "configs/modsec-crs/extra.conf; }\\n")
file("nginx/www/server-http/custom.conf", "include " .. T .. "extra.inc;\\n")
file("configs/modsec-crs/extra.conf", "SecRuleEngine On\\n")
assert(affected({ "configs/modsec-crs/extra.conf" }) == 1)
""",
    )


@needs_lua
def test_only_what_rules_alone_load_counts_as_rules(tmp_path):
    rules(
        tmp_path,
        """
for _, path in ipairs({ "nginx/http/http3.modsec-crs", "nginx/modsec/a.conf", "nginx/www/crs-plugins-after/a.conf",
    "configs/crs-plugins-before/www/a.conf", "cache/modsecurity/crs-plugins.json" }) do
    assert(modsec.rules_only(T .. path), path)
end
for _, path in ipairs({ "nginx/www/server.conf", "nginx/www/server-http/modsecurity.conf", "configs/server-http/a.conf",
    "nginx/modsec/server-http/a.conf", "cache/modsecurity/other", "nginx/variables" }) do
    assert(not modsec.rules_only(T .. path), path)
end
""",
    )


@needs_lua
def test_the_budget_shrinks_with_the_workers_and_never_reaches_zero(tmp_path):
    rules(tmp_path, "assert(modsec.most(1) == 4 and modsec.most(4) == 4 and modsec.most(8) == 3 and modsec.most(64) == 1)")


# A custom config that denies, written after the reload was recorded.
ADD = 'reloaded()\nfile("configs/modsec/deny.conf", "SecRule REQUEST_URI \\"@streq /x\\" \\"id:3,deny\\"")\n'
SAME_PUSH = "push(SAME)"


@needs_lua
def test_new_rules_are_built_then_swapped_in_the_turn_of_the_settings(tmp_path):
    rules(
        tmp_path,
        ADD + """
local commit, sleep = datastore.commit, ngx.sleep
datastore.static.commit = function(config) note("tables") return commit(config) end
ngx.sleep = function(s) note("sleep") return sleep(s) end
local ok, why = hotapply.apply(push(SAME))
assert(ok, why)
local text = seen()
-- The coordinator counts and drops its count, the worker builds, and nothing runs between the two swaps.
assert(text:find(FILE .. ",abort", 1, true), text)
assert(text:find(FILE .. ",step", 1, true), text)
assert(text:find("commit,tables", 1, true), text)
assert(#inits == 0)
""",
    )


@needs_lua
def test_rules_a_worker_cannot_load_are_not_committed(tmp_path):
    rules(
        tmp_path,
        ADD + """
step_error = "syntax error"
local ok, why, committed = hotapply.apply(push(SAME))
assert(not ok and not committed and why:find("syntax error", 1, true), tostring(why))
local text = seen()
assert(not text:find("commit", 1, true) and text:sub(-5) == "abort", text)
assert(not datastore.current() and not io.open(TMP .. "/hot.applied"))
""",
    )


@needs_lua
def test_more_sets_than_a_worker_may_hold_are_refused_before_any_worker_is_asked(tmp_path):
    rules(
        tmp_path,
        ADD + """
pending, live = 2, 3
local ok, why = hotapply.apply(push(SAME))
assert(not ok and why:find("would exceed the 4", 1, true), tostring(why))
assert(not seen():find("step", 1, true) and not io.open(TMP .. "/hot.target"))
""",
    )


@needs_lua
def test_a_module_without_the_interface_reloads(tmp_path):
    rules(
        tmp_path,
        ADD + """
modsec.C = {}
local ok, why = hotapply.apply(push(SAME))
assert(not ok and why:find("can't change rules without a reload", 1, true), tostring(why))
""",
    )


@needs_lua
def test_a_failed_audit_preflight_reloads(tmp_path):
    rules(
        tmp_path,
        """
local failing = source:gsub('local AUDIT = .-\\nlocal AUDIT_OK', 'local AUDIT = "sh -c \\'echo failed\\' sh"\\nlocal AUDIT_OK')
hotapply = assert((loadstring or load)(failing, "hotapply"))()
"""
        + ADD
        + """
local ok, why = hotapply.apply(push(SAME))
assert(not ok and why:find("audit preflight failed", 1, true), tostring(why))
""",
    )


@needs_lua
def test_settings_that_change_no_rules_file_build_nothing(tmp_path):
    rules(tmp_path, f"reloaded()\nassert(hotapply.apply({NEW}))\nassert(seen() == '')")


@needs_lua
def test_a_respawned_worker_builds_the_rules_the_master_does_not_have(tmp_path):
    rules(
        tmp_path,
        ADD + """
assert(hotapply.apply(push(SAME)))
datastore.commit(nil)
seen()
-- Sets it shares with no other worker yet: the budget does not keep it on the old rules.
pending, live = 9, 0
local respawned = assert((loadstring or load)(source, "hotapply"))()
respawned.start_worker()
local text = seen()
assert(text == "refuse 1," .. FILE .. ",step,commit,refuse 0", text)
""",
    )


@needs_lua
def test_a_respawned_worker_without_the_rules_refuses_until_it_has_them(tmp_path):
    """The module refuses, so a location with an access_by_lua of its own and the default server are covered too."""
    rules(
        tmp_path,
        ADD + """
assert(hotapply.apply(push(SAME)))
datastore.commit(nil)
seen()
local access = function() return "served" end
package.loaded.bw_phases = { access = access }
step_error = "no such file"
local respawned = assert((loadstring or load)(source, "hotapply"))()
respawned.start_worker()
local text = seen()
assert(text:sub(1, 9) == "refuse 1," and not text:find("refuse 0", 1, true), text)
assert(package.loaded.bw_phases.access == access)
-- Still failing: switched on once, not again.
now = now + 5
timer(false)
text = seen()
assert(not text:find("refuse", 1, true), text)
step_error = nil
now = now + 5
timer(false)
text = seen()
assert(text:sub(-16) == ",commit,refuse 0", text)
""",
    )


@needs_lua
def test_rules_no_directive_names_are_not_applied(tmp_path):
    """Nothing would be rebuilt, and the change would pass for applied."""
    rules(
        tmp_path,
        ADD + """
blocks = 0
local ok, why, committed = hotapply.apply(push(SAME))
assert(not ok and not committed and why:find("no loaded rules to replace", 1, true), tostring(why))
local text = seen()
assert(text:sub(-5) == "abort" and not text:find("step", 1, true), text)
assert(not io.open(TMP .. "/hot.target"))
""",
    )


@needs_lua
@pytest.mark.parametrize("server_type, fits", [("stream", True), ("http", False)])
def test_only_a_stream_service_may_have_rules_nothing_loads(tmp_path, server_type, fits):
    """A stream service gets the HTTP templates rendered and never included: a change of every service's rules has
    nothing to replace there. The same answer for an HTTP service means its change would not be applied."""
    rules(
        tmp_path,
        f"""
assert(require("bunkerweb.datastore"):new(ngx.shared.internalstore):set("variables", {{ global = {{}}, st = {{ SERVER_TYPE = "{server_type}" }} }}, nil, true))
blocks = 0
local ok, why = modsec.fits({{ T .. "nginx/st/server-http/modsecurity-rules.conf.modsec" }}, 4)
assert((ok == true) == {str(fits).lower()}, tostring(why))
""",
    )


@needs_lua
def test_a_module_that_cannot_refuse_reloads(tmp_path):
    rules(
        tmp_path,
        ADD + """
modsec.C.bw_modsec_refuse = nil
local ok, why = hotapply.apply(push(SAME))
assert(not ok and why:find("can't change rules without a reload", 1, true), tostring(why))
""",
    )


# A worker forked from the master after ADD was applied: tables of the last reload, its own module state.
RESPAWN = ADD + """
assert(hotapply.apply(push(SAME)))
local errors = {}
package.loaded["bunkerweb.logger"] = { new = function()
    return { log = function(_, level, message) if level == ngx.ERR then errors[#errors + 1] = message end end }
end }
local function respawn()
    datastore.commit(nil)
    seen()
    assert((loadstring or load)(source, "hotapply"))().start_worker()
    return seen()
end
local function retry()
    now = now + 5
    timer(false)
    return seen()
end
local function named(part)
    local count = 0
    for _, message in ipairs(errors) do
        if message:find(part, 1, true) then count = count + 1 end
    end
    return count
end
local function original(path)
    local handle = io.open(T .. path)
    if not handle then return nil end
    local text = handle:read("*a")
    handle:close()
    return text
end
local function put_back(path, text)
    if text then file(path, text) else os.remove(T .. path) end
end
"""


@needs_lua
@pytest.mark.parametrize(
    "path, text",
    [
        ("configs/modsec/off.conf", '"SecRuleEngine Off\\n"'),  # one more in an included folder
        ("configs/modsec/deny.conf", '"SecRuleEngine Off\\n"'),  # changed
        ("configs/modsec/deny.conf", "nil"),  # gone
        ("cache/modsecurity/crs/plugins/wp/words.data", '"two\\n"'),  # a data file of a rule
        ("nginx/www/server-http/modsecurity-rules.conf.modsec", '"SecRuleEngine Off\\n"'),
    ],
)
def test_a_respawned_worker_refuses_files_that_were_not_applied(tmp_path, path, text):
    rules(
        tmp_path,
        RESPAWN + f"""
local path = "{path}"
local before = original(path)
put_back(path, {text})
local got = respawn()
assert(got == "refuse 1,abort", got)
assert(retry() == "abort")
assert(named(path) == 1, table.concat(errors, " | "))
put_back(path, before)
got = retry()
assert(got == FILE .. ",step,commit,refuse 0", got)
""",
    )


@needs_lua
@pytest.mark.parametrize("put_it_back", ["false", "true"])
def test_a_file_replaced_while_the_rules_are_read_is_not_swapped_in(tmp_path, put_it_back):
    """Put back with the same content too: only the time of the change then says what was read."""
    rules(
        tmp_path,
        RESPAWN + f"""
local path = "configs/modsec/deny.conf"
local before, step = original(path), modsec.C.bw_modsec_stage_step
modsec.C.bw_modsec_stage_step = function(err)
    os.execute("sleep 0.05")
    file(path, "SecRuleEngine Off\\n")
    if {put_it_back} then file(path, before) end
    return step(err)
end
local got = respawn()
assert(got == "refuse 1," .. FILE .. ",step,abort", got)
assert(named("deny.conf") == 1, table.concat(errors, " | "))
modsec.C.bw_modsec_stage_step = step
put_back(path, before)
got = retry()
assert(got == FILE .. ",step,commit,refuse 0", got)
""",
    )


@needs_lua
def test_a_coordinator_does_not_commit_files_replaced_while_it_read_them(tmp_path):
    rules(
        tmp_path,
        ADD + """
local step = modsec.C.bw_modsec_stage_step
modsec.C.bw_modsec_stage_step = function(err)
    os.execute("sleep 0.05")
    file("configs/modsec/deny.conf", "SecRuleEngine Off\\n")
    return step(err)
end
local ok, why, committed = hotapply.apply(push(SAME))
assert(not ok and not committed and why:find("deny.conf", 1, true), tostring(why))
assert(not io.open(TMP .. "/hot.applied"))
""",
    )


@needs_lua
def test_the_record_outlives_an_apply_that_changes_settings_only(tmp_path):
    rules(
        tmp_path,
        RESPAWN + f"""
assert(hotapply.apply({NEW}))
file("configs/modsec/off.conf", "SecRuleEngine Off\\n")
local got = respawn()
assert(got == "refuse 1,abort", got)
os.remove(T .. "configs/modsec/off.conf")
assert(retry() == FILE .. ",step,commit,refuse 0")
""",
    )


@needs_lua
@pytest.mark.parametrize(
    "damage",
    [
        'os.remove(TMP .. "/hot.applied")',  # a cleanup of /var/tmp
        'io.open(TMP .. "/hot.applied", "w"):close()',
        'assert(os.execute("chmod 000 " .. TMP .. "/hot.applied"))',
        # The shared dict lost the key: the file alone says there is something that can't be read.
        'ngx.shared.internalstore:delete("hot_committed_cycle") io.open(TMP .. "/hot.applied", "w"):close()',
    ],
)
def test_a_respawned_worker_that_cannot_read_what_was_applied_refuses(tmp_path, damage):
    if "chmod" in damage and os.geteuid() == 0:
        pytest.skip("root reads it anyway")
    rules(
        tmp_path,
        RESPAWN + f"""
{damage}
local got = respawn()
assert(got == "refuse 1", got)
assert(retry() == "")
if ngx.shared.internalstore:get("hot_committed_cycle") then
    local ok, why = hotapply.apply(push(SAME))
    assert(not ok and why:find("record of what was applied is lost", 1, true), tostring(why))
end
""",
    )


@needs_lua
def test_a_state_file_left_by_an_older_cycle_refuses_nothing(tmp_path):
    rules(
        tmp_path,
        RESPAWN + """
ngx.shared.internalstore:set("hot_committed_cycle", "1.000")
io.open(TMP .. "/hot.applied", "w"):close()
assert(respawn() == "")
os.remove(TMP .. "/hot.applied")
assert(respawn() == "")
""",
    )


@needs_lua
def test_rules_that_read_a_file_no_push_is_checked_against_are_reloaded(tmp_path):
    rules(
        tmp_path,
        """
local outside = TMP .. "/outside.conf"
io.open(outside, "w"):close()
file("configs/modsec/far.conf", "Include " .. outside .. "\\n")
local n, why = affected({ "configs/modsec/far.conf" })
assert(not n and why:find("not among the files", 1, true), tostring(why))
""",
    )


@needs_lua
@pytest.mark.parametrize("line", ['SecRuleScript {} \\"id:5,deny\\"', "SecUnicodeMapFile {} 20127", "SecGeoLookupDb {}"])
def test_a_file_a_directive_reads_marks_its_rules_file(tmp_path, line):
    rules(
        tmp_path,
        f"""
file("cache/read.lua", "one")
file("configs/modsec/read.conf", (("{line}\\n"):gsub("{{}}", T .. "cache/read.lua")))
assert(affected({{ "cache/read.lua" }}) == 1)
""",
    )


@needs_lua
def test_inline_rules_that_read_a_file_are_reloaded(tmp_path):
    rules(
        tmp_path,
        """
file("nginx/www/server-http/custom.conf", "modsecurity_rules 'SecRule ARGS \\"@pmFromFile /x.data\\" \\"id:9,deny\\"';\\n")
local n, why = affected({ "configs/modsec/deny.conf" })
assert(not n and why:find("include or read files", 1, true), tostring(why))
""",
    )


@needs_lua
def test_a_stream_worker_has_no_rules_to_load(tmp_path):
    rules(
        tmp_path,
        ADD + """
assert(hotapply.apply(push(SAME)))
seen()
ngx.config.subsystem = "stream"
ngx.shared.internalstore_stream, ngx.shared.datastore_stream = ngx.shared.internalstore, ngx.shared.datastore
local content = io.open(TMP .. "/hot.applied"):read("*a"):gsub("^(%d+ %S+) %S+", "%1 " .. string.format("%.3f", datastore.cycle))
local handle = io.open(TMP .. "/hot.applied", "w")
handle:write(content)
handle:close()
local stream = assert((loadstring or load)(source, "hotapply"))()
stream.start_worker()
assert(seen() == "", "a stream worker touched the rules")
assert(io.open(TMP .. "/hot.ack.stream.42"):read("*a"):find(" 1 applied", 1, true))
""",
    )


# A rule that reads a file of a plugin whose init() takes new cache files live: its rule set has to read it again too.
def reading(line, before=""):
    return f"""
declared.blacklist = {{ cache = true }}
local LIST = T .. "cache/blacklist/ip.list"
file("configs/modsec/list.conf", {line} .. "\\n")
{before}
reloaded()
file("cache/blacklist/ip.list", "10.0.0.2")
"""


READS = [
    "'SecRule REMOTE_ADDR \"@ipMatchFromFile ' .. LIST .. '\" \"id:7,deny\"'",
    "'SecRule ARGS \"@pmFromFile ' .. LIST .. '\" \"id:7,deny\"'",
    '"Include " .. LIST',
    '"Include " .. T .. "cache/blacklist/*.list"',
]


@needs_lua
@pytest.mark.parametrize("line", READS)
def test_rules_that_read_a_changed_cache_file_are_built_again(tmp_path, line):
    rules(
        tmp_path,
        reading(line) + """
local ok, why = hotapply.apply(push(SAME))
assert(ok, why)
local text = seen()
assert(text:find(FILE .. ",step", 1, true) and text:find("commit", 1, true), text)
assert(table.concat(inits, ",") == "blacklist", table.concat(inits, ","))
local state = io.open(TMP .. "/hot.applied"):read("*a")
assert(state:find("\\t1\\t" .. ROOT, 1, true), state)
assert(state:find("\\t" .. LIST, 1, true), state)
-- A worker started afterwards has the master's sets, with the old content.
datastore.commit(nil)
local respawned = assert((loadstring or load)(source, "hotapply"))()
respawned.start_worker()
local after = seen()
assert(after == "refuse 1," .. FILE .. ",step,commit,refuse 0", after)
""",
    )


@needs_lua
def test_rules_that_read_no_cache_file_are_not_built_again(tmp_path):
    rules(
        tmp_path,
        reading('\'SecRule ARGS "@streq /var" "id:7,deny"\'') + "local ok, why = hotapply.apply(push(SAME))\nassert(ok, why)\nassert(seen() == '')",
    )


@needs_lua
@pytest.mark.parametrize(
    "broken, reason",
    [
        ("modsec.C = {}", "can't change rules without a reload"),
        ("step_error = 'no such file'", "no such file"),
        # Already there at the last reload: only the cache file changed, and what reads it cannot be told.
        ('file("configs/modsec/far.conf", "Include relative/*/*.conf\\n")', "can't tell what"),
    ],
)
def test_rules_that_read_a_changed_cache_file_and_cannot_be_built_are_reloaded(tmp_path, broken, reason):
    rules(
        tmp_path,
        reading(READS[0], broken) + f"""
local ok, why, committed = hotapply.apply(push(SAME))
assert(not ok and not committed and why:find("{reason}", 1, true), tostring(why))
assert(not io.open(TMP .. "/hot.applied"))
""",
    )


@needs_lua
def test_a_cache_file_nginx_includes_is_left_to_the_plugins_declaration(tmp_path):
    rules(
        tmp_path,
        """
declared.blacklist = { cache = true }
file("nginx/www/server-http/list.conf", "include " .. T .. "cache/blacklist/ip.list;\\n")
reloaded()
file("cache/blacklist/ip.list", "10.0.0.2")
local ok, why = hotapply.apply(push(SAME))
assert(ok, why)
assert(seen() == "")
""",
    )

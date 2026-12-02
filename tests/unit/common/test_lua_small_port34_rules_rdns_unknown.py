"""A DNS outage must not decide a composite rule (follow-up of the reverse-DNS port, lane P-LUA-RDNS).

``utils.rdns_forward_confirmed`` returns ``nil, nil, true`` when the forward lookup of a matching PTR
failed (a resolver outage), and ``nil, nil, false`` for a real mismatch. ``rules.match_term`` compared the
first value with ``nil`` only, so an outage read as "not confirmed": a ``NOT rdns:`` term then matched, and
the per-term cache stored the false for 24 hours. The term has to be unknown, like any term the engine cannot
evaluate: ``evaluate`` skips a rule holding one (before negation), and ``term_truth`` never caches it.

The real ``src/bw/lua/bunkerweb/rules.lua`` runs under plain ``lua`` with ``utils`` stubbed.
"""

import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
MODULE = ROOT / "src" / "bw" / "lua" / "bunkerweb" / "rules.lua"

pytestmark = pytest.mark.skipif(shutil.which("lua") is None, reason="the lua interpreter is not installed")

HARNESS = """
ngx = { ERR = "ERR" }
package.loaded["resty.ipmatcher"] = { new = function() return { match = function() return false end } end }

-- what the forward-confirmation stub answers: "confirmed", "mismatch" (a real negative) or "failed" (outage)
FORWARD = "confirmed"
package.loaded["bunkerweb.utils"] = {
    get_rdns = function() return { "host.example.com" } end,
    rdns_forward_confirmed = function(_, suffixes)
        if FORWARD == "confirmed" then return suffixes[1], "host.example.com" end
        return nil, nil, FORWARD == "failed"
    end,
    regex_match = function() return nil end,
}
local rules = dofile("__MODULE__")

local CACHE, SETS = {}, 0
local opts = {
    ctx = { bw = { remote_addr = "198.51.100.7", ip_is_global = true } },
    rdns_forward_confirm = true,
    cache_get = function(key) return CACHE[key] end,
    cache_set = function(key, value) SETS = SETS + 1; CACHE[key] = value end,
}
local function fold(text)
    local parsed = { { id = "R_1", text = text, terms = rules.parse(text) } }
    return rules.evaluate(parsed, opts) ~= nil
end
local function out(label, value) print(label .. "=" .. tostring(value)) end

__BODY__
"""


def run(body: str) -> dict:
    script = HARNESS.replace("__MODULE__", MODULE.as_posix()).replace("__BODY__", body)
    done = subprocess.run([str(shutil.which("lua")), "-e", script], capture_output=True, text=True, cwd=ROOT, timeout=60)
    assert done.returncode == 0, done.stdout + done.stderr
    return dict(line.split("=", 1) for line in done.stdout.splitlines())


def test_a_failed_forward_lookup_is_an_unknown_term_that_is_not_cached():
    got = run("""
local term = rules.parse("rdns:.example.com")[1]
FORWARD = "failed"
out("truth", rules.term_truth(term, opts))
out("sets", SETS)
out("plain", fold("rdns:.example.com"))
out("negated", fold("NOT rdns:.example.com"))
out("sets_after", SETS)
""")
    assert got["truth"] == "nil"
    assert got["sets"] == "0" and got["sets_after"] == "0", "an outage must not be cached as a truth value"
    assert got["plain"] == "false"
    assert got["negated"] == "false", "NOT over an unknown term must not turn the outage into a match"


def test_a_later_successful_lookup_decides_the_term():
    got = run("""
FORWARD = "failed"
out("during_outage", fold("rdns:.example.com"))
FORWARD = "confirmed"
out("after_recovery", fold("rdns:.example.com"))
out("sets", SETS)
""")
    assert got["during_outage"] == "false"
    assert got["after_recovery"] == "true"
    assert got["sets"] == "1", "the confirmed answer is cached once"


def test_a_real_mismatch_is_still_a_definite_negative_and_is_cached():
    got = run("""
FORWARD = "mismatch"
out("plain", fold("rdns:.example.com"))
out("negated", fold("NOT rdns:.example.com"))
out("sets", SETS)
""")
    assert got["plain"] == "false"
    assert got["negated"] == "true", "a PTR that does not forward-confirm is a definite no, so NOT matches"
    assert got["sets"] == "1", "the definite negative is cached once and reused"


def test_an_unknown_term_drops_its_rule_in_an_and_and_leaves_the_next_rule_to_decide():
    got = run("""
FORWARD = "failed"
local text = "rdns:.example.com AND ip:198.51.100.0/24"
local parsed = {
    { id = "R_1", text = text, terms = rules.parse(text) },
    { id = "R_2", text = "country:FR", terms = rules.parse("country:FR") },
}
opts.ctx.bw.country = "FR"
local hit = rules.evaluate(parsed, opts)
out("winner", hit and hit.id)
""")
    assert got["winner"] == "R_2"

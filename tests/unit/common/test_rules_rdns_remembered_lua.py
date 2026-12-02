"""A composite rule must tell a remembered rDNS failure from a fresh one, like the flat lists do.

``utils.get_rdns`` returns ``nil, err, remembered``; ``remembered`` is true when the failure only comes
from the DNS failure cache. The flat BLACKLIST_RDNS pass logs a remembered failure at INFO and a fresh one
at ERR. ``rules.match_term`` dropped the third value, so every cached resolver failure was logged at ERR on
every request that evaluated a composite rule with an ``rdns:`` term.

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
ngx = { ERR = "ERR", INFO = "INFO" }
package.loaded["resty.ipmatcher"] = { new = function() return { match = function() return false end } end }

-- what get_rdns answers: a failure, remembered or not
REMEMBERED = false
package.loaded["bunkerweb.utils"] = {
    get_rdns = function() return nil, "dns timeout", REMEMBERED end,
    rdns_forward_confirmed = function() return nil, nil, false end,
    regex_match = function() return nil end,
}
local rules = dofile("__MODULE__")

local LOGS = {}
local opts = {
    ctx = { bw = { remote_addr = "198.51.100.7", ip_is_global = true } },
    rdns_forward_confirm = %s,
    logger = { log = function(_, level, msg) LOGS[#LOGS + 1] = level .. ":" .. msg end },
}
local function out(label, value) print(label .. "=" .. tostring(value)) end

local term = rules.parse("rdns:.example.com")[1]
out("fresh_truth", rules.match_term(term, opts))
out("fresh_log", LOGS[#LOGS])
REMEMBERED = true
out("remembered_truth", rules.match_term(term, opts))
out("remembered_log", LOGS[#LOGS])
out("logs", #LOGS)
"""


def run(forward_confirm: str) -> dict:
    script = HARNESS.replace("__MODULE__", MODULE.as_posix()) % forward_confirm
    done = subprocess.run([str(shutil.which("lua")), "-e", script], capture_output=True, text=True, cwd=ROOT, timeout=60)
    assert done.returncode == 0, done.stdout + done.stderr
    return dict(line.split("=", 1) for line in done.stdout.splitlines())


@pytest.mark.parametrize("forward_confirm", ["true", "false"])
def test_a_remembered_rdns_failure_is_logged_below_error(forward_confirm):
    got = run(forward_confirm)
    assert got["fresh_truth"] == "nil" and got["remembered_truth"] == "nil", "an rDNS failure stays an unknown term"
    assert got["fresh_log"].startswith("ERR:"), "a fresh resolver failure is an error"
    assert got["remembered_log"].startswith("INFO:"), "a failure remembered from the cache is not an error again"
    assert got["logs"] == "2"

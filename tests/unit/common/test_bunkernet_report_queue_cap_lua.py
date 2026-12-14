"""The queue of pending BunkerNet reports is capped (port of dev ``89483d31a``).

``plugin_bunkernet_reports`` lives in the ban shared dictionary and the sender only drains it when it runs, so an
unbounded queue (or an oversized report) can fill the zone the bans share. At most 100 reports of 32 KiB each are
queued; a report refused by the cap is dropped and its IP is not marked as reported, so it is retried later.
"""

import json

import pytest
import test_bunkernet_coverage_lua as coverage  # type: ignore
from _bunkernet_lua_helpers import BASE_LUA, LUA, PLUGIN_LUA, last_json, run_lua  # type: ignore

pytestmark = pytest.mark.skipif(LUA is None, reason="no lua interpreter on PATH")

BOUNDARIES = coverage.BOUNDARIES


def run(body):
    return last_json(run_lua(BASE_LUA + PLUGIN_LUA + BOUNDARIES + f"\nlocal plugin=dofile({json.dumps(str(coverage.MODULE))})\n" + body))


NEW = coverage.NEW


def test_full_report_queue_retains_fifo_and_accepts_work_after_drain():
    out = run(NEW + """
local first
for i=1,101 do
    p.ctx.bw.remote_addr="192.0.2." .. i
    p:log()
end
local before=#REPORTS
first=table.remove(REPORTS,1)
p:log()
emit({before=before, first=first.ip, second=REPORTS[1].ip, last=REPORTS[#REPORTS].ip, length=#REPORTS})
""")
    assert out == {"before": 100, "first": "192.0.2.1", "second": "192.0.2.2", "last": "192.0.2.101", "length": 100}


def test_oversize_report_leaves_room_for_next_report():
    out = run(NEW + """
p.ctx.bw.request_uri=string.rep("x", 32768)
p:log()
p.ctx.bw.request_uri="/small"
p:log()
emit({count=#REPORTS, url=REPORTS[1].url})
""")
    assert out == {"count": 1, "url": "/small"}


def test_a_busy_queue_drops_the_report_without_marking_the_ip():
    out = run(NEW + """
LOCKED=true
local result=p:log()
emit({result=result, count=#REPORTS, recent=next(RECENT)})
""")
    assert out["result"]["ret"] is True
    assert out["result"]["msg"] == "report queue busy"
    assert out["count"] == 0 and out.get("recent") is None

"""Dev d95c8bc9d (#4084), UI half, on 1.7: report scans read Redis in small batches and the panes count a request once.

* An uncertified list is scanned from the instances' own buffer or from Redis in chunks. A report can hold
  tens of kB of matched data, and 25 pipelined chunks of 2000 of them were one multi-hundred-MB reply: the scan
  now reads 256 rows per command, one command at a time.
* The panes built from several instances' reports counted a report twice when two workers (or two instances)
  returned the same id, so a pane advertised more rows than the table listed.

The Lua half (the shared-dict query keeping every status) is NOT ported: see the lane report.
"""

import json

from app.models.instance import InstancesUtils


class _Pipeline:
    def __init__(self, redis):
        self.redis = redis
        self.queued = []

    def lrange(self, key, start, end):
        self.queued.append((key, start, end))

    def execute(self):
        self.redis.batches.append(len(self.queued))
        return [self.redis.lrange(*call) for call in self.queued]


class _Redis:
    def __init__(self, entries):
        self.entries = entries
        self.ranges = []
        self.batches = []

    def llen(self, _key):
        return len(self.entries)

    def lrange(self, _key, start, end):
        self.ranges.append((start, end))
        return self.entries[start : end + 1]

    def pipeline(self, transaction=False):
        return _Pipeline(self)


def _report(i):
    return json.dumps({"id": f"r{i}", "date": i, "ip": "192.0.2.1", "data": {"matched_vars": ["x" * 1000]}}).encode()


def test_the_streaming_pane_scan_reads_256_rows_one_command_at_a_time():
    redis = _Redis([_report(i) for i in range(1000)])

    counts = InstancesUtils.__new__(InstancesUtils)._get_redis_pane_counts_streaming_fallback(redis, max_requests=1000, pane_fields=["ip"])

    assert counts["ip"] == {"192.0.2.1": {"total": 1000, "count": 1000}}
    assert redis.ranges and all(end - start + 1 <= 256 for start, end in redis.ranges)
    assert set(redis.batches) == {1}


def test_the_report_query_scan_reads_256_rows_one_command_at_a_time(monkeypatch):
    import sys
    import types

    redis = _Redis([_report(i) for i in range(1000)])
    stub = types.ModuleType("app.routes.utils")
    stub.get_redis_client = lambda: redis
    monkeypatch.setitem(sys.modules, "app.routes.utils", stub)
    utils = InstancesUtils.__new__(InstancesUtils)
    monkeypatch.setattr(InstancesUtils, "_get_max_blocked_requests_redis", lambda self: 1000)
    monkeypatch.setattr(InstancesUtils, "_get_redis_fast_page_certified", lambda *a, **k: False, raising=False)

    result = utils.get_reports_query(count_only=True, search="r")

    assert result["total"] == 1000
    assert redis.ranges and all(end - start + 1 <= 256 for start, end in redis.ranges)
    assert set(redis.batches) == {1}


def test_panes_count_a_report_returned_twice_once():
    reports = [
        {"id": "a", "ip": "10.0.0.1", "date": 1},
        {"id": "a", "ip": "10.0.0.1", "date": 1},
        {"id": "b", "ip": "10.0.0.2", "date": 2},
    ]

    counts = InstancesUtils.__new__(InstancesUtils)._calculate_pane_counts(reports, reports)

    assert counts["ip"] == {"10.0.0.1": {"total": 1, "count": 1}, "10.0.0.2": {"total": 1, "count": 1}}


def test_panes_keep_reports_without_an_id():
    reports = [{"ip": "10.0.0.1"}, {"ip": "10.0.0.1"}]

    counts = InstancesUtils.__new__(InstancesUtils)._calculate_pane_counts(reports, reports)

    assert counts["ip"] == {"10.0.0.1": {"total": 2, "count": 2}}

"""#4261: a stored report whose matched data is not valid UTF-8 must stay on the Reports page.

ModSecurity keeps the variable after CRS transformations, so accented text can reach the Redis
``requests`` list as raw latin-1 bytes (``conserv\\xe9s``). The metrics writer counts such a row
(Redis' ``cjson`` does not validate UTF-8), so the facets and the certificate include it: every
reader of the list has to decode it too, with the invalid bytes replaced by U+FFFD, or the list
and the totals disagree.
"""

import json
from datetime import datetime
from time import time
from unittest.mock import MagicMock

import pytest

from app.models import instance as instance_module
from app.models.instance import Instance, InstancesUtils
from _ui_core_helpers import FakeRedis, report, seed
from redis_keys import facet_key, initialized_key, requests_key  # type: ignore

NOW = datetime(2026, 10, 26, 12, 0, 0)
REQ = requests_key(False)
LATIN1 = b"conserv\xe9s"
REPLACED = "conserv�s"


def raw_latin1(rep) -> bytes:
    """The writer's JSON for ``rep``, with the accented word stored as latin-1 instead of UTF-8."""
    return json.dumps(rep, ensure_ascii=False).encode().replace("conservés".encode(), LATIN1)


def bad(i, **extra):
    return report(i, data={"matched_vars": ["conservés"], "ids": ["941100"]}, **extra)


@pytest.fixture(autouse=True)
def _clear_home_cache():
    instance_module._HOME_AGG_CACHE.clear()
    yield
    instance_module._HOME_AGG_CACHE.clear()


@pytest.fixture
def db():
    database = MagicMock()
    database.get_config.return_value = {"METRICS_MAX_BLOCKED_REQUESTS_REDIS": "100"}
    return database


@pytest.fixture
def utils(db, redis, routes_utils):
    routes_utils.client = redis
    return InstancesUtils(db)


@pytest.fixture
def mixed(redis):
    """Three certified reports, the middle one holding latin-1 bytes, as the writer leaves them."""
    seed(redis, [report(1), bad(2), report(3)])
    redis.lists[REQ][1] = raw_latin1(bad(2))
    with pytest.raises(UnicodeDecodeError):
        redis.lists[REQ][1].decode()
    return redis


def matched(rep):
    return rep["data"]["matched_vars"]


class TestReportsPage:
    def test_fast_page_keeps_the_report_and_the_total(self, utils, mixed):
        out = utils.get_reports_query(start=0, length=10)
        assert [r["id"] for r in out["data"]] == ["r3", "r2", "r1"]
        assert matched(out["data"][1]) == [REPLACED]
        assert (out["total"], out["filtered"]) == (3, 3)

    def test_streaming_scan_total_matches_the_certificate(self, utils, mixed):
        out = utils.get_reports_query(search="p2", length=10)
        assert [r["id"] for r in out["data"]] == ["r2"]
        assert matched(out["data"][0]) == [REPLACED]
        assert out["total"] == 3

    def test_count_only_scan_counts_the_report(self, utils, mixed):
        out = utils.get_reports_query(count_only=True, search="p")
        assert (out["total"], out["filtered"]) == (3, 3)

    def test_streaming_pane_counts_include_the_report(self, utils, mixed):
        out = utils.get_reports_query(search="p", length=10)
        assert sum(v["total"] for v in out["pane_counts"]["url"].values()) == 3
        assert out["pane_counts"]["url"]["/p2"] == {"total": 1, "count": 1}

    def test_pane_fallback_agrees_with_the_facets(self, utils, mixed):
        facets = utils.get_reports_pane_counts()
        scan = utils._get_redis_pane_counts_streaming_fallback(mixed, max_requests=100, pane_fields=["url", "country"])
        assert sum(v["total"] for v in facets["url"].values()) == 3
        assert {k: v for k, v in scan["url"].items()} == facets["url"]

    def test_report_data_is_returned_with_replacement(self, utils, mixed):
        assert utils.get_report_data("r2") == {"matched_vars": [REPLACED], "ids": ["941100"]}

    def test_get_metrics_requests_lists_every_report(self, utils, mixed):
        out = utils.get_metrics("requests", instances=[])
        assert [r["id"] for r in out["requests"]] == ["r1", "r2", "r3"]
        assert matched(out["requests"][1]) == [REPLACED]

    def test_home_aggregates_count_the_report(self, utils, redis):
        now = time()
        rows = [report(1, date=now - 60), bad(2, date=now - 120), report(3, date=now - 180)]
        redis.lists[REQ] = [json.dumps(r).encode() for r in rows]
        redis.lists[REQ][1] = raw_latin1(rows[1])
        out = utils.get_home_aggregates(hours=24)
        assert sum(out["request_statuses"].values()) == 3
        assert sum(out["request_countries"][c]["blocked"] for c in out["request_countries"]) == 3


class TestStillSkipped:
    def test_non_json_entry_is_not_listed_and_valid_ones_are_untouched(self, utils, redis):
        seed(redis, [report(1), report(3)], certified=False)
        redis.lists[REQ].insert(1, b"{broken \xe9")
        out = utils.get_reports_query(search="p", length=10)
        assert [r["id"] for r in out["data"]] == ["r3", "r1"]
        assert out["total"] == 2

    def test_valid_utf8_report_is_unchanged(self, utils, redis):
        seed(redis, [bad(1)])
        out = utils.get_reports_query(length=10)
        assert matched(out["data"][0]) == ["conservés"]
        assert out["data"][0] == bad(1)


class TestBanEvidence:
    def evidence(self):
        events = [{"n": 1, "ua": "conservés"}, {"n": 2}]
        return json.dumps({"ban_id": "b:1", "events": events, "score": 9}, ensure_ascii=False).encode().replace("conservés".encode(), LATIN1)

    def test_redis_evidence_with_latin1_bytes_is_resolved(self, utils, redis):
        redis.kv[f"{REQ}:ban_evidence:b:1"] = self.evidence()
        result = utils._resolve_ban_evidence({"ban_id": "b:1"}, redis, instances=[])
        assert [e["n"] for e in result] == [1, 2]
        assert result[0]["ua"] == REPLACED

    def test_evidence_reaches_the_report_data_lookup(self, utils, redis):
        seed(redis, [report(1, data={"ban_id": "b:1"})])
        redis.kv[f"{REQ}:ban_evidence:b:1"] = self.evidence()
        assert [e["n"] for e in utils.get_report_data("r1")] == [1, 2]


class TestInstanceApiPath:
    """Without Redis the UI reads ``/metrics/requests`` through ``requests``: its JSON decoding is already lenient."""

    def test_response_with_latin1_bytes_decodes_with_replacement(self):
        import requests

        resp = requests.models.Response()
        resp.status_code = 200
        resp.headers["Content-Type"] = "application/json"
        resp.encoding = requests.utils.get_encoding_from_headers(resp.headers)  # what the HTTP adapter sets
        resp._content = b'{"requests": [{"id": "r2", "data": {"matched_vars": ["' + LATIN1 + b'"]}}]}'
        assert resp.json()["requests"][0]["data"]["matched_vars"] == [REPLACED]

    def test_instance_reports_pass_through_unchanged(self, utils, fake_caller):
        data = {"a": {"msg": {"requests": [{"id": "x", "date": 1, "data": {"matched_vars": [REPLACED]}}]}}}
        a = Instance("a", "a", "ui", "up", "static", NOW, NOW, fake_caller(default=(True, data)))
        assert matched(utils.get_reports(instances=[a])[0]) == [REPLACED]


class TestOtherEncodingsStillAccepted:
    """``json.loads(bytes)`` detects BOM, UTF-16 and UTF-32: the lenient decoder must not narrow that."""

    DOC = {"id": "a", "date": 5, "data": {"matched_vars": ["conservés"]}}

    @pytest.mark.parametrize(
        "codec",
        ["utf-8-sig", "utf-16", "utf-16-le", "utf-16-be", "utf-32", "utf-32-le", "utf-32-be"],
    )
    def test_report_is_decoded(self, codec):
        raw = json.dumps(self.DOC, ensure_ascii=False).encode(codec)
        assert InstancesUtils._decode_redis_report(raw) == self.DOC

    def test_latin1_still_yields_the_replacement_character(self):
        assert InstancesUtils._decode_redis_report(raw_latin1(bad(1)))["data"]["matched_vars"] == [REPLACED]


class TestFacetLabelCollision:
    """Two raw facet keys that differ only in invalid bytes show as one label: their counts add up."""

    def seed_facets(self, redis, monkeypatch, extra=None, limit=None):
        fields = {b"/p\xe9": b"1", b"/p\xe8": b"2", **(extra or {})}
        seed(redis, [report(i) for i in range(sum(int(v) for v in fields.values()))])
        redis.hashes[facet_key(False, "url")] = fields
        if limit:
            monkeypatch.setattr(InstancesUtils, "_REPORT_PANE_MAX_VALUES", limit)

    def test_counts_of_colliding_labels_are_summed(self, utils, redis, monkeypatch):
        self.seed_facets(redis, monkeypatch)
        counts = utils._get_redis_pane_counts_from_facets(redis, ["url"])
        assert counts["url"] == {"/p�": {"total": 3, "count": 3}}

    def test_top_n_ranks_the_summed_value(self, utils, redis, monkeypatch):
        self.seed_facets(redis, monkeypatch, extra={b"/z": b"2"}, limit=1)
        counts = utils._get_redis_pane_counts_from_facets(redis, ["url"])
        assert counts["url"] == {"/p�": {"total": 3, "count": 3}}


class PagedRedis(FakeRedis):
    """FakeRedis whose HSCAN pages are cheap, so a hash above the HGETALL cap can be scanned in a test."""

    PAGE = 1000

    def hscan(self, key, cursor=0, count=1000):
        self._hit("hscan")
        if key not in self._scan_items:
            self._scan_items[key] = list(self.hashes.get(key, {}).items())
        items = self._scan_items[key]
        page = dict(items[cursor : cursor + self.PAGE])  # noqa: E203
        nxt = cursor + self.PAGE
        return (0 if nxt >= len(items) else nxt), page

    _scan_items: dict = {}

    def __init__(self):
        super().__init__()
        self._scan_items = {}


def certify(redis, fields):
    """Make ``fields`` the one ``url`` facet hash of a certified list whose rows are not read."""
    total = sum(int(v) for v in fields.values())
    redis.hashes[facet_key(False, "url")] = fields
    redis.lists[REQ] = [b"{}"] * total
    redis.kv[initialized_key(False)] = json.dumps({"version": 2, "length": total, "valid": total, "nonfast": 0}).encode()


def reference_counts(fields, limit):
    """What a plain dict over every decoded label gives: the semantics the bounded merge must keep."""
    summed = {}
    for raw, count in fields.items():
        label = raw.decode("utf-8", "replace") or "N/A"
        summed[label] = summed.get(label, 0) + int(count)
    # HEAD keeps the largest (count, label) pairs, so a tie goes to the greater label; the page lists them count desc, label asc.
    top = sorted(((count, label) for label, count in summed.items()), reverse=True)[:limit]
    return {label: {"total": count, "count": count} for count, label in sorted(top, key=lambda item: (-item[0], item[1]))}


class TestFacetLabelMemory:
    """Ordinary labels stay in the bounded top-N heap; only labels that can collide are summed in a dict."""

    def test_distinct_ordinary_labels_are_not_retained(self, utils, monkeypatch):
        import tracemalloc

        redis = PagedRedis()
        monkeypatch.setattr(InstancesUtils, "_REPORT_PANE_MAX_VALUES", 10)
        assert 60_000 > InstancesUtils._FACET_HGETALL_MAX  # the HSCAN path
        certify(redis, {f"/page/{i}".encode(): b"1" for i in range(60_000)})
        # A first pass builds the fake's scan index and does the lazy imports, so only the merge itself is measured.
        utils._get_redis_pane_counts_from_facets(redis, ["url"])
        redis.calls.clear()

        tracemalloc.start()
        try:
            counts = utils._get_redis_pane_counts_from_facets(redis, ["url"])
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()

        assert len(counts["url"]) == 10
        assert "hscan" in redis.calls and "hgetall" not in redis.calls
        # One HSCAN page and a 10-slot heap, not 60,000 labels (about 8 MiB when every label is kept).
        assert peak < 1024 * 1024, f"peak {peak} bytes"


class TestFacetLabelMerge:
    def check(self, utils, redis, monkeypatch, fields, limit):
        monkeypatch.setattr(InstancesUtils, "_REPORT_PANE_MAX_VALUES", limit)
        certify(redis, fields)
        assert utils._get_redis_pane_counts_from_facets(redis, ["url"])["url"] == reference_counts(fields, limit)

    def test_collidable_label_enters_the_top_n_only_after_summing(self, utils, redis, monkeypatch):
        fields = {b"/a": b"5", b"/b": b"4", b"/c\xe9": b"3", b"/c\xe8": b"3"}
        monkeypatch.setattr(InstancesUtils, "_REPORT_PANE_MAX_VALUES", 2)
        certify(redis, fields)
        counts = utils._get_redis_pane_counts_from_facets(redis, ["url"])
        assert list(counts["url"].items()) == [("/c�", {"total": 6, "count": 6}), ("/a", {"total": 5, "count": 5})]
        assert counts["url"] == reference_counts(fields, 2)

    def test_empty_key_and_na_key_are_summed(self, utils, redis, monkeypatch):
        fields = {b"": b"3", b"N/A": b"3", b"/a": b"5", b"/b": b"4"}
        monkeypatch.setattr(InstancesUtils, "_REPORT_PANE_MAX_VALUES", 2)
        certify(redis, fields)
        counts = utils._get_redis_pane_counts_from_facets(redis, ["url"])
        assert list(counts["url"].items()) == [("N/A", {"total": 6, "count": 6}), ("/a", {"total": 5, "count": 5})]
        assert counts["url"] == reference_counts(fields, 2)

    def test_literal_replacement_character_collides_with_invalid_bytes(self, utils, redis, monkeypatch):
        self.check(utils, redis, monkeypatch, {"/p�".encode(): b"2", b"/p\xe9": b"2", b"/q": b"3"}, 1)

    @pytest.mark.parametrize("limit", [0, 1, 3, 7, 50])
    def test_random_mix_equals_the_dict_reference(self, utils, redis, monkeypatch, limit):
        from random import Random

        rng = Random(4261 + limit)
        pool = [b"", b"N/A", b"/x\xe9", b"/x\xe8", "/x�".encode(), b"\xff", b"\xfe"] + [f"/ok/{i}".encode() for i in range(40)]
        fields = {}
        for key in pool:
            fields[key] = str(rng.randint(1, 6)).encode()
        self.check(utils, redis, monkeypatch, fields, limit)

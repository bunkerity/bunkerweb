"""Dev fa7ab059d (#4261) on 1.7: a stored report or ban evidence holding invalid UTF-8 stays on the Reports page.

ModSecurity keeps the matched data after CRS transformations, so accented text can reach the Redis `requests`
list as raw latin-1 bytes. `json.loads` raised on it and every Redis reader skipped the row without a log line:
the report left the page and its totals. The bytes are now decoded with replacement (U+FFFD). Facet labels that
decode to the same text have their counts summed instead of the last one overwriting the others.
"""

import json
from random import Random

import pytest
from redis_keys import facet_key  # type: ignore

from app.models.instance import InstancesUtils

LATIN1 = b"conserv\xe9s"
REPLACED = "conserv�s"
BAN_ID = "http:" + "a" * 32


def raw_latin1(rep) -> bytes:
    """The writer's JSON for ``rep``, with the accented word stored as latin-1 instead of UTF-8."""
    return json.dumps(rep, ensure_ascii=False).encode().replace("conservés".encode(), LATIN1)


def _report(idx, **data):
    return {"id": f"r{idx}", "date": idx, "data": data or {"matched_vars": ["conservés"]}}


class FakeRedis:
    def __init__(self, entries=(), kv=None, hashes=None):
        self.entries = list(entries)
        self.kv = kv or {}
        self.hashes = hashes or {}

    def llen(self, _key):
        return len(self.entries)

    def lrange(self, _key, start, end):
        return self.entries[start : end + 1] if 0 <= start < len(self.entries) else []

    def get(self, key):
        return self.kv.get(key)

    def hlen(self, key):
        return len(self.hashes.get(key, {}))

    def hgetall(self, key):
        return dict(self.hashes.get(key, {}))


@pytest.fixture
def utils():
    return InstancesUtils.__new__(InstancesUtils)


# ── reports ────────────────────────────────────────────────────────────────────


def test_a_report_with_latin1_bytes_is_decoded_with_replacement():
    decoded = InstancesUtils._decode_redis_report(raw_latin1(_report(2)))

    assert decoded["data"]["matched_vars"] == [REPLACED]


def test_a_valid_utf8_report_is_unchanged():
    raw = json.dumps(_report(2), ensure_ascii=False).encode()

    assert InstancesUtils._decode_redis_report(raw) == _report(2)


def test_a_truncated_sequence_cannot_swallow_the_closing_quote():
    assert InstancesUtils._decode_redis_report(b'{"id": "a", "v": "x\xc3", "w": "<b>"}') == {"id": "a", "v": "x�", "w": "<b>"}


def test_invalid_bytes_outside_a_string_are_still_rejected():
    assert InstancesUtils._decode_redis_report(b'{"id": \xe9"a"}') is None


@pytest.mark.parametrize("codec", ["utf-8-sig", "utf-16", "utf-16-le", "utf-16-be", "utf-32", "utf-32-le", "utf-32-be"])
def test_other_json_encodings_are_still_accepted(codec):
    doc = {"id": "a", "date": 5, "data": {"matched_vars": ["conservés"]}}

    assert InstancesUtils._decode_redis_report(json.dumps(doc, ensure_ascii=False).encode(codec)) == doc


def test_the_fast_page_keeps_the_latin1_report(utils):
    entries = [json.dumps(_report(1)).encode(), raw_latin1(_report(2)), json.dumps(_report(3)).encode()]

    total, reports = utils._get_redis_requests_fast_page(FakeRedis(entries), max_requests=100, start=0, length=10, order_dir="desc")

    assert (total, [r["id"] for r in reports]) == (3, ["r3", "r2", "r1"])
    assert reports[1]["data"]["matched_vars"] == [REPLACED]


def test_the_fast_page_still_skips_what_is_not_json(utils):
    entries = [json.dumps(_report(1)).encode(), b"{broken \xe9", json.dumps(_report(3)).encode()]

    _, reports = utils._get_redis_requests_fast_page(FakeRedis(entries), max_requests=100, start=0, length=10, order_dir="desc")

    assert [r["id"] for r in reports] == ["r3", "r1"]


# ── ban evidence ───────────────────────────────────────────────────────────────


def test_redis_ban_evidence_with_latin1_bytes_is_resolved(utils, monkeypatch):
    from app.models import instance as instance_module

    events = [{"n": 1, "ua": "conservés"}, {"n": 2}]
    payload = json.dumps({"ban_id": BAN_ID, "events": events, "score": 9}, ensure_ascii=False).encode().replace("conservés".encode(), LATIN1)
    key = f"{instance_module.requests_key(False)}:ban_evidence:{BAN_ID}"

    result = utils._resolve_ban_evidence({"ban_id": BAN_ID, "event_count": 2}, FakeRedis(kv={key: payload}), instances=[])

    assert [event["n"] for event in result] == [1, 2]
    assert result[0]["ua"] == REPLACED


# ── facet labels that decode to the same text ──────────────────────────────────


def _counts(utils, monkeypatch, fields, limit=50):
    monkeypatch.setattr(InstancesUtils, "_REPORT_PANE_MAX_VALUES", limit)
    return utils._get_redis_pane_counts_from_facets(FakeRedis(hashes={facet_key(False, "url"): fields}), ["url"])["url"]


def _reference(fields, limit):
    """A plain dict over every decoded label: the semantics the bounded merge must keep."""
    summed = {}
    for raw, count in fields.items():
        label = raw.decode("utf-8", "replace") or "N/A"
        summed[label] = summed.get(label, 0) + int(count)
    top = sorted(((count, label) for label, count in summed.items()), reverse=True)[:limit]
    return {label: {"total": count, "count": count} for count, label in sorted(top, key=lambda item: (-item[0], item[1]))}


def test_counts_of_colliding_labels_are_summed(utils, monkeypatch):
    assert _counts(utils, monkeypatch, {b"/p\xe9": b"1", b"/p\xe8": b"2"}) == {"/p�": {"total": 3, "count": 3}}


def test_the_top_n_ranks_the_summed_value(utils, monkeypatch):
    counts = _counts(utils, monkeypatch, {b"/p\xe9": b"1", b"/p\xe8": b"2", b"/z": b"2"}, limit=1)

    assert counts == {"/p�": {"total": 3, "count": 3}}


def test_the_empty_key_and_the_na_key_are_summed(utils, monkeypatch):
    fields = {b"": b"3", b"N/A": b"3", b"/a": b"5", b"/b": b"4"}

    counts = _counts(utils, monkeypatch, fields, limit=2)

    assert list(counts.items()) == [("N/A", {"total": 6, "count": 6}), ("/a", {"total": 5, "count": 5})]
    assert counts == _reference(fields, 2)


@pytest.mark.parametrize("limit", [1, 3, 7, 50])
def test_a_random_mix_equals_the_dict_reference(utils, monkeypatch, limit):
    rng = Random(4261 + limit)
    pool = [b"", b"N/A", b"/x\xe9", b"/x\xe8", "/x�".encode(), b"\xff", b"\xfe"] + [f"/ok/{i}".encode() for i in range(40)]
    fields = {key: str(rng.randint(1, 6)).encode() for key in pool}

    assert _counts(utils, monkeypatch, fields, limit) == _reference(fields, limit)

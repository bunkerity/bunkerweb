"""The retired Data-Shield Critical preset downloads the free Community Standard list (dev 49c019d68)."""

import json
import logging
from types import SimpleNamespace

import pytest
import requests

from common_utils import bytes_hash
from test_lists_port_download import Cache, ROOT, run_job

CRITICAL = "ip:laurent-minne-data-shield-critical"
STANDARD = "https://raw.githubusercontent.com/duggytuxy/Data-Shield_IPv4_Blocklist/refs/heads/main/prod_data-shield_ipv4_blocklist.txt"
RETIRED = "https://raw.githubusercontent.com/duggytuxy/Data-Shield_IPv4_Blocklist/refs/heads/main/prod_critical_data-shield_ipv4_blocklist.txt"
OLD = b"192.0.2.1\n"
NEW = b"198.51.100.2\n"


def cache_name(url):
    return f"{bytes_hash(url, algorithm='sha1')}.list"


@pytest.fixture
def served(monkeypatch):
    """requests.get answers from ``routes``; every requested URL is recorded."""
    calls, routes = [], {STANDARD: (200, NEW)}

    def get(url, **kwargs):
        calls.append(url)
        status, body = routes.get(url, (404, b"not found"))
        return SimpleNamespace(status_code=status, content=body, headers={})

    monkeypatch.setattr(requests, "get", get)
    monkeypatch.setattr("time.sleep", lambda _: None)
    return calls, routes


def run(cache, monkeypatch):
    return run_job("blacklist", "", cache, monkeypatch, BLACKLIST_COMMUNITY_LISTS=CRITICAL)


def test_retired_preset_downloads_the_standard_list_and_says_so(tmp_path, monkeypatch, served, caplog):
    calls, _ = served
    cache = Cache(tmp_path / "cache")
    with caplog.at_level(logging.WARNING):
        assert run(cache, monkeypatch) == 1
    assert calls == [STANDARD], "the retired URL answers 404 and must never be requested"
    assert cache.data["lists.example", "IP.list"] == NEW
    assert [r for r in caplog.records if "deprecated" in r.getMessage() and CRITICAL in r.getMessage()]


def test_retired_cache_serves_until_the_replacement_has_data(tmp_path, monkeypatch, served):
    calls, routes = served
    cache = Cache(tmp_path / "cache")
    cache.cache_file(cache_name(RETIRED), b"# Downloaded from " + RETIRED.encode() + b"\n" + OLD)
    routes[STANDARD] = (503, b"unavailable")

    assert run(cache, monkeypatch) == 3, "the list changed while a feed failed"
    assert cache.data["lists.example", "IP.list"] == OLD
    assert ("", cache_name(RETIRED)) in cache.data, "the only copy of the data must survive the cleanup"
    assert calls == [STANDARD]

    routes[STANDARD] = (200, NEW)
    assert run(cache, monkeypatch) == 1
    assert cache.data["lists.example", "IP.list"] == NEW
    assert ("", cache_name(RETIRED)) not in cache.data, "once the replacement has data the retired cache is cleaned"


def test_preset_catalog_and_docs_follow_the_alias():
    plugin = json.loads((ROOT / "src/common/core/blacklist/plugin.json").read_text())
    presets = {option["id"]: option for option in plugin["settings"]["BLACKLIST_COMMUNITY_LISTS"]["multiselect"]}
    assert presets[CRITICAL]["value"] == presets["ip:laurent-minne-data-shield-aggressive"]["value"] == STANDARD
    assert "retired" in presets[CRITICAL]["label"].lower()
    for suffix in ("", ".de", ".es", ".fr", ".zh"):
        text = (ROOT / f"src/common/core/blacklist/README{suffix}.md").read_text()
        assert "prod_critical_data-shield" not in text
        assert "data-shield.eu" in text

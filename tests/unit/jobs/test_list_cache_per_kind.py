"""One URL used for two list kinds: each kind keeps its own parsed cache, cold and warm."""

from types import SimpleNamespace

import pytest
import requests

from common_utils import bytes_hash
from test_lists_port_download import Cache, run_job

PLUGINS = ("blacklist", "greylist", "whitelist")
URL = "https://feeds.example/mixed"
MIXED = b"192.0.2.1\n/admin\n"
SERVICE = "lists.example"


def kind_file(kind, url=URL):
    return f"{bytes_hash(f'{kind} {url}', algorithm='sha1')}.list"


@pytest.fixture
def fetch(monkeypatch):
    calls = []
    responses = {URL: (200, MIXED)}

    def get(url, **kwargs):
        calls.append(url)
        status, body = responses[url]
        return SimpleNamespace(status_code=status, content=body, headers={})

    monkeypatch.setattr(requests, "get", get)
    monkeypatch.setattr("time.sleep", lambda _: None)
    return responses, calls


def run(plugin, cache, monkeypatch, **kinds):
    return run_job(plugin, kinds.pop("IP", ""), cache, monkeypatch, **{f"{plugin.upper()}_{kind}_URLS": url for kind, url in kinds.items()})


@pytest.mark.parametrize("plugin", PLUGINS)
def test_shared_url_feeds_each_kind_its_own_entries_cold_and_warm(plugin, tmp_path, fetch, monkeypatch):
    _, calls = fetch
    cache = Cache(tmp_path / "cache")

    assert run(plugin, cache, monkeypatch, IP=URL, URI=URL) == 1
    assert cache.data[SERVICE, "IP.list"] == b"192.0.2.1\n"
    assert cache.data[SERVICE, "URI.list"] == b"/admin\n"
    assert calls == [URL], "the body is downloaded once for both kinds"
    assert {"IP", "URI"} == {kind for kind in ("IP", "URI") if ("", kind_file(kind)) in cache.data}

    # warm run: every kind hits its own cache
    assert run(plugin, cache, monkeypatch, IP=URL, URI=URL) == 0
    assert cache.data[SERVICE, "IP.list"] == b"192.0.2.1\n"
    assert cache.data[SERVICE, "URI.list"] == b"/admin\n"
    assert calls == [URL]


@pytest.mark.parametrize("plugin", PLUGINS)
def test_kind_without_valid_entry_does_not_starve_the_next_kind(plugin, tmp_path, fetch, monkeypatch):
    fetch[0][URL] = (200, b"/admin\n")
    cache = Cache(tmp_path / "cache")

    # ASN is read before URI and finds nothing in the body: that is not a failure of the URL for URI
    assert run(plugin, cache, monkeypatch, ASN=URL, URI=URL) == 3
    assert cache.data[SERVICE, "URI.list"] == b"/admin\n"
    assert (SERVICE, "ASN.list") not in cache.data


@pytest.mark.parametrize("plugin", PLUGINS)
def test_url_only_cache_is_a_fallback_and_goes_once_the_kind_has_its_own(plugin, tmp_path, fetch, monkeypatch):
    responses, _ = fetch
    cache = Cache(tmp_path / "cache")
    legacy = f"{bytes_hash(URL, algorithm='sha1')}.list"
    cache.cache_file(legacy, b"# Downloaded from " + URL.encode() + b"\n192.0.2.9\n")

    responses[URL] = (503, b"")
    assert run(plugin, cache, monkeypatch, IP=URL) == 3
    assert cache.data[SERVICE, "IP.list"] == b"192.0.2.9\n"
    assert ("", legacy) in cache.data, "kept while the kind has no data of its own"

    responses[URL] = (200, MIXED)
    assert run(plugin, cache, monkeypatch, IP=URL) == 1
    assert cache.data[SERVICE, "IP.list"] == b"192.0.2.1\n"
    assert ("", legacy) not in cache.data
    assert ("", kind_file("IP")) in cache.data

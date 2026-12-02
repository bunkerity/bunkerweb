"""Failed refreshes retain each feed; intervals gate actual download jobs."""

import datetime
import json
import re
from time import time
from types import SimpleNamespace

import pytest
import requests

from common_utils import bytes_hash
from test_lists_port_download import Cache, ROOT, run_job

PLUGINS = ("blacklist", "greylist", "whitelist")
URL = "https://feeds.example/list"
OLD = b"192.0.2.1\n"
NEW = b"198.51.100.2\n"


class TimedCache(Cache):
    def __init__(self, path):
        super().__init__(path)
        self.updated = {}

    def cache_file(self, name, data, service_id="", **kwargs):
        result = super().cache_file(name, data, service_id=service_id, **kwargs)
        self.updated[service_id, name] = time()
        return result

    def get_cache(self, name, **kwargs):
        cached = super().get_cache(name, **kwargs)
        if cached:
            cached["last_update"] = self.updated["", name]
        return cached


def seed(cache, url=URL, body=OLD, age=7200, kind="IP"):
    name = f"{bytes_hash(f'{kind} {url}', algorithm='sha1')}.list"  # parsed entries are cached per kind
    cache.cache_file(name, b"# Downloaded from " + url.encode() + b"\n" + body)
    cache.updated["", name] -= age
    return name


@pytest.fixture
def cache(tmp_path):
    return TimedCache(tmp_path / "cache")


@pytest.fixture
def fetch(monkeypatch):
    calls = []
    responses = {URL: (200, NEW)}

    def get(url, **kwargs):
        calls.append(url)
        response = responses[url]
        if isinstance(response, Exception):
            raise response
        status, body = response
        return SimpleNamespace(status_code=status, content=body, headers={})

    monkeypatch.setattr(requests, "get", get)
    monkeypatch.setattr("time.sleep", lambda _: None)
    return responses, calls


@pytest.mark.parametrize("plugin", PLUGINS)
@pytest.mark.parametrize(
    "failure", [(503, b"unavailable"), (200, b""), (200, b"invalid-ip\n"), requests.Timeout("timed out"), requests.ConnectionError("refused")]
)
@pytest.mark.parametrize("mixed", [False, True])
def test_failed_refresh_keeps_feed_and_publishes_only_changed_material(plugin, failure, mixed, cache, fetch, monkeypatch):
    responses, calls = fetch
    responses[URL] = failure
    name = seed(cache)
    timestamp = cache.updated["", name]
    healthy = "https://feeds.example/healthy"
    responses[healthy] = (200, NEW)
    urls = f"{URL} {healthy}" if mixed else URL
    cache.cache_file("IP.list", OLD, service_id="lists.example")

    assert run_job(plugin, urls, cache, monkeypatch) == (3 if mixed else 2)
    assert cache.data["lists.example", "IP.list"] == (OLD + NEW if mixed else OLD)
    assert cache.data["", name].endswith(OLD)
    assert cache.updated["", name] == timestamp
    assert URL in calls


@pytest.mark.parametrize("plugin", PLUGINS)
@pytest.mark.parametrize("kind", ["IP", "RDNS", "ASN", "USER_AGENT", "URI", "IGNORE_IP", "IGNORE_RDNS", "IGNORE_ASN", "IGNORE_USER_AGENT", "IGNORE_URI"])
def test_failed_refresh_revalidates_kind_without_wrapping_cached_user_agent(plugin, kind, cache, fetch, monkeypatch):
    if kind.startswith("IGNORE_") and plugin != "blacklist":
        pytest.skip("Ignore URL families belong to blacklist")
    raw = {"IP": OLD, "RDNS": b"EXAMPLE.COM\n", "ASN": b"AS123\n", "USER_AGENT": b"(?:\\b)Example Bot(?:\\b)\n", "URI": b"/admin\n"}[
        kind.removeprefix("IGNORE_")
    ]
    expected = {"RDNS": b"example.com\n", "ASN": b"123\n"}.get(kind.removeprefix("IGNORE_"), raw)
    seed(cache, body=raw, kind=kind)
    fetch[0][URL] = (503, b"")
    assert run_job(plugin, URL if kind == "IP" else "", cache, monkeypatch, **{f"{plugin.upper()}_{kind}_URLS": URL}) == 3
    assert cache.data["lists.example", f"{kind}.list"] == expected


@pytest.mark.parametrize("plugin", PLUGINS)
def test_missing_local_file_keeps_url_cache(plugin, cache, monkeypatch, tmp_path):
    url = (tmp_path / "missing.txt").as_uri()
    name = seed(cache, url)
    assert run_job(plugin, url, cache, monkeypatch) == 3
    assert cache.data["lists.example", "IP.list"] == OLD
    assert cache.data["", name].endswith(OLD)


@pytest.mark.parametrize("plugin", PLUGINS)
def test_same_failed_feed_retained_for_every_service(plugin, cache, fetch, monkeypatch):
    seed(cache)
    fetch[0][URL] = (503, b"")
    env = {"MULTISITE": "yes", "SERVER_NAME": "first.example second.example"}
    for service in ("first.example", "second.example"):
        env.update({f"{service}_USE_{plugin.upper()}": "yes", f"{service}_{plugin.upper()}_IP_URLS": URL, f"{service}_BLACKLIST_COMMUNITY_LISTS": ""})
    assert run_job(plugin, "", cache, monkeypatch, **env) == 3
    assert fetch[1] == [URL]
    assert all(cache.data[service, "IP.list"] == OLD for service in ("first.example", "second.example"))


@pytest.mark.parametrize("plugin", PLUGINS)
@pytest.mark.parametrize(
    ("interval", "age", "refresh"),
    [
        (None, 1800, False),
        (None, 3600, True),
        ("24h", 10800, False),
        ("24h", 90000, True),
        ("86400", 10800, False),
        ("1d", 90000, True),
        ("0", 60, True),
        ("0", -60, True),
        ("500ms", 0.1, False),
        ("500ms", 2, True),
        ("invalid", 1800, False),
        ("invalid", 5400, True),
    ],
)
def test_interval_gates_fetch(plugin, interval, age, refresh, cache, fetch, monkeypatch):
    now = int(time())

    class FixedDatetime(datetime.datetime):
        @classmethod
        def now(cls, tz=None):
            return cls.fromtimestamp(now, tz)

    monkeypatch.setattr(datetime, "datetime", FixedDatetime)
    name = seed(cache, age=0)
    cache.updated["", name] = now - age
    env = {} if interval is None else {f"{plugin.upper()}_URLS_REFRESH_INTERVAL": interval}
    assert run_job(plugin, URL, cache, monkeypatch, **env) == 1
    assert fetch[1] == ([URL] if refresh else [])
    assert cache.data["lists.example", "IP.list"] == (NEW if refresh else OLD)


@pytest.mark.parametrize("plugin", PLUGINS)
def test_uncached_url_ignores_long_interval_and_unchanged_refresh_exits_zero(plugin, cache, fetch, monkeypatch):
    env = {f"{plugin.upper()}_URLS_REFRESH_INTERVAL": "24h"}
    assert run_job(plugin, URL, cache, monkeypatch, **env) == 1
    assert fetch[1] == [URL]
    env[f"{plugin.upper()}_URLS_REFRESH_INTERVAL"] = "0"
    assert run_job(plugin, URL, cache, monkeypatch, **env) == 0
    assert fetch[1] == [URL, URL]


@pytest.mark.parametrize("plugin", PLUGINS)
@pytest.mark.parametrize("services", ["daily.example hourly.example", "hourly.example daily.example"])
def test_multisite_override_and_shared_url_convergence(plugin, services, cache, fetch, monkeypatch):
    seed(cache, age=10800)
    env = {"MULTISITE": "yes", "SERVER_NAME": services, f"{plugin.upper()}_URLS_REFRESH_INTERVAL": "24h"}
    for service in services.split():
        env.update({f"{service}_USE_{plugin.upper()}": "yes", f"{service}_{plugin.upper()}_IP_URLS": URL, f"{service}_BLACKLIST_COMMUNITY_LISTS": ""})
    env[f"hourly.example_{plugin.upper()}_URLS_REFRESH_INTERVAL"] = "1h"
    assert run_job(plugin, "", cache, monkeypatch, **env) == 1
    assert fetch[1] == [URL]
    assert cache.data["hourly.example", "IP.list"] == NEW
    assert run_job(plugin, "", cache, monkeypatch, **env) in (0, 1)
    assert fetch[1] == [URL]
    assert cache.data["daily.example", "IP.list"] == NEW


@pytest.mark.parametrize("plugin", PLUGINS)
def test_refresh_setting_schema_and_localized_docs(plugin):
    path = ROOT / "src/common/core" / plugin
    name = f"{plugin.upper()}_URLS_REFRESH_INTERVAL"
    setting = json.loads((path / "plugin.json").read_text())["settings"].get(name)
    assert setting is not None, "URL refresh interval setting is missing"
    assert (setting["default"], setting["context"], setting["type"]) == ("1h", "multisite", "text")
    for value in ("0", "3600", "500ms", "1s", "60m", "24h", "1d", "1w", "1M", "1y"):
        assert re.search(setting["regex"], value), value
    for value in ("", "-1", "1.5h", "daily", "1H", "1h30m", " 1h", "1h ", "１２h", "1h\nOTHER=yes"):
        assert not re.search(setting["regex"], value), value
    for suffix in ("", ".de", ".es", ".fr", ".zh"):
        assert name in (path / f"README{suffix}.md").read_text()

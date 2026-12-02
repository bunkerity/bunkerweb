"""DNSBL, RealIP and robots.txt feed jobs: a removed feed leaves the cache, a failed feed keeps its last valid entries.

Dev 1.6.19 fixes ported by lane P-FEEDS (3024c0709, 8026347f4). Exit codes are the job protocol: 1 changed, 2 failed, 3 changed AND failed.
"""

import logging
import os
import runpy
import sys
from pathlib import Path
from time import time
from types import SimpleNamespace

import pytest

from common_utils import bytes_hash

ROOT = Path(os.environ.get("BW_LISTS_PORT_ROOT", Path(__file__).resolve().parents[3]))
SERVICE = "lists.example"

OLD = b"192.0.2.1\n"
NEW = b"198.51.100.2\n"
ROBOTS_OLD = b"Disallow: /old\n"
ROBOTS_NEW = b"Disallow: /new\n"

JOBS = {
    "dnsbl": SimpleNamespace(
        script="dnsbl/jobs/dnsbl-download.py",
        env=lambda urls: {"USE_DNSBL": "yes", "DNSBL_IGNORE_IP_URLS": urls},
        multisite=lambda a, b, url: {f"{a}_USE_DNSBL": "yes", f"{a}_DNSBL_IGNORE_IP_URLS": url, f"{b}_USE_DNSBL": "yes", f"{b}_DNSBL_IGNORE_IP_URLS": ""},
        out=(SERVICE, "IGNORE_IP.list"),
        stale_other=("b.example", "IGNORE_IP.list"),
        old=OLD,
        new=NEW,
    ),
    "realip": SimpleNamespace(
        script="realip/jobs/realip-download.py",
        env=lambda urls: {"USE_REAL_IP": "yes", "REAL_IP_FROM_URLS": urls},
        multisite=lambda a, b, url: {f"{a}_USE_REAL_IP": "yes", f"{a}_REAL_IP_FROM_URLS": url, "REAL_IP_FROM_URLS": ""},
        out=("", "combined.list"),
        stale_other=("a.example", "combined.list"),
        old=OLD,
        new=NEW,
    ),
    "robotstxt": SimpleNamespace(
        script="robotstxt/jobs/robots-txt-download.py",
        env=lambda urls: {"USE_ROBOTSTXT": "yes", "ROBOTSTXT_URLS": urls},
        multisite=lambda a, b, url: {f"{a}_USE_ROBOTSTXT": "yes", f"{a}_ROBOTSTXT_URLS": url, f"{b}_USE_ROBOTSTXT": "yes", f"{b}_ROBOTSTXT_URLS": ""},
        out=(SERVICE, "rules.list"),
        stale_other=("b.example", "rules.list"),
        old=ROBOTS_OLD,
        new=ROBOTS_NEW,
    ),
}
URL = "https://feeds.example/list"


class FeedCache:
    """The slice of ``Job`` the feed jobs use. ``del_cache`` takes relative names only, as the database stores them."""

    def __init__(self, path):
        self.job_path = path
        self.data = {}
        self.updated = {}
        self.deleted = []
        self.fail_delete = False

    def get_cache(self, name, service_id="", **kwargs):
        data = self.data.get((service_id, name))
        if data is None:
            return None
        return {"last_update": self.updated.get((service_id, name), time()), "data": data}

    def cache_file(self, name, data, service_id="", **kwargs):
        self.data[service_id, name] = data
        self.updated[service_id, name] = time()
        path = self.job_path / service_id / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return True, ""

    def cache_hash(self, name, service_id=""):
        data = self.data.get((service_id, name))
        return bytes_hash(data) if data is not None else None

    def del_cache(self, name, service_id="", db_first=False):
        if not isinstance(name, str) or "/" in name:
            return False, "expected relative cache name"
        if self.fail_delete:
            return False, "database refused"
        self.deleted.append((service_id, name))
        self.data.pop((service_id, name), None)
        (self.job_path / service_id / name).unlink(missing_ok=True)
        return True, ""

    def age(self, url, seconds=7200):
        name = f"{bytes_hash(url, algorithm='sha1')}.list"
        self.updated["", name] = time() - seconds


@pytest.fixture
def cache(tmp_path):
    return FeedCache(tmp_path / "cache")


def seed_url(cache, url, body, age=7200):
    name = f"{bytes_hash(url, algorithm='sha1')}.list"
    cache.cache_file(name, b"# Downloaded from " + url.encode() + b"\n" + body)
    cache.age(url, age)
    return name


def run(job, cache, monkeypatch, env):
    for key in list(os.environ):
        if "DNSBL" in key or "REAL_IP" in key or "ROBOTSTXT" in key or key in ("MULTISITE", "SERVER_NAME"):
            monkeypatch.delenv(key)
    for key, value in {"SERVER_NAME": SERVICE, "MULTISITE": "no", **env}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setitem(sys.modules, "jobs", SimpleNamespace(Job=lambda *args: cache))
    monkeypatch.setitem(sys.modules, "logger", SimpleNamespace(getLogger=logging.getLogger))
    with pytest.raises(SystemExit) as result:
        runpy.run_path(str(ROOT / "src/common/core" / JOBS[job].script))
    return result.value.code


@pytest.mark.parametrize("job", JOBS)
def test_removing_every_feed_publishes_the_deletion(job, cache, monkeypatch):
    spec = JOBS[job]
    seed_url(cache, URL, spec.old)
    cache.cache_file(spec.out[1], spec.old, service_id=spec.out[0])
    assert run(job, cache, monkeypatch, spec.env("")) == 1
    assert not cache.data, "the feed cache and the published list must both go"
    assert (spec.out[0], spec.out[1]) in cache.deleted
    assert run(job, cache, monkeypatch, spec.env("")) == 0


@pytest.mark.parametrize("job", JOBS)
def test_unused_url_cache_is_deleted_by_relative_name(job, cache, monkeypatch, url_server):
    spec = JOBS[job]
    url_server.routes["/feed"] = (200, spec.old, {})
    url = url_server.http("/feed")
    cache.cache_file("removed.list", b"# old feed\n" + spec.old)
    assert run(job, cache, monkeypatch, spec.env(url)) == 1
    assert ("", "removed.list") not in cache.data
    assert ("", "removed.list") in cache.deleted


@pytest.mark.parametrize("job", ("dnsbl", "robotstxt"))
def test_service_left_without_feed_loses_its_list_and_exits_one(job, cache, monkeypatch, url_server):
    spec = JOBS[job]
    url_server.routes["/feed"] = (200, spec.old, {})
    url = url_server.http("/feed")
    env = {"MULTISITE": "yes", "SERVER_NAME": "a.example b.example", **spec.multisite("a.example", "b.example", url)}
    cache.cache_file(spec.out[1], spec.old, service_id="a.example")
    cache.cache_file(spec.out[1], spec.old, service_id="b.example")
    # a.example is current already: only b.example's deletion is news
    seed_url(cache, url, spec.old, age=10)
    assert run(job, cache, monkeypatch, env) == 1
    assert ("b.example", spec.out[1]) not in cache.data
    assert ("a.example", spec.out[1]) in cache.data


def test_realip_global_list_is_dropped_when_its_feed_is_removed(cache, monkeypatch, url_server):
    spec = JOBS["realip"]
    url_server.routes["/feed"] = (200, spec.old, {})
    url = url_server.http("/feed")
    env = {"MULTISITE": "yes", "SERVER_NAME": "a.example", "a.example_USE_REAL_IP": "yes", "a.example_REAL_IP_FROM_URLS": url, "REAL_IP_FROM_URLS": ""}
    cache.cache_file("combined.list", spec.old)
    cache.cache_file("combined.list", spec.old, service_id="a.example")
    seed_url(cache, url, spec.old, age=10)
    assert run("realip", cache, monkeypatch, env) == 1
    assert ("", "combined.list") not in cache.data
    assert ("a.example", "combined.list") in cache.data


@pytest.mark.parametrize("job", JOBS)
@pytest.mark.parametrize("failure", [(503, b"unavailable"), (200, b"")])
def test_failed_feed_keeps_its_last_valid_entries_next_to_a_healthy_one(job, failure, cache, monkeypatch, url_server):
    spec = JOBS[job]
    url_server.routes["/bad"] = (failure[0], failure[1], {})
    url_server.routes["/good"] = (200, spec.new, {})
    bad, good = url_server.http("/bad"), url_server.http("/good")
    seed_url(cache, bad, spec.old)
    cache.cache_file(spec.out[1], spec.old, service_id=spec.out[0])
    assert run(job, cache, monkeypatch, spec.env(f"{bad} {good}")) == 3
    assert cache.data[spec.out] == b"\n".join(sorted((spec.old + spec.new).splitlines())) + b"\n"
    assert cache.data["", f"{bytes_hash(bad, algorithm='sha1')}.list"].endswith(spec.old), "the failed feed's cache must stay as it was"


@pytest.mark.parametrize("job", JOBS)
def test_feed_returning_only_invalid_lines_is_a_failure_that_keeps_the_cache(job, cache, monkeypatch, url_server):
    spec = JOBS[job]
    url_server.routes["/junk"] = (200, b"<html>not a list</html>\n", {})
    url_server.routes["/good"] = (200, spec.new, {})
    junk, good = url_server.http("/junk"), url_server.http("/good")
    name = seed_url(cache, junk, spec.old)
    assert run(job, cache, monkeypatch, spec.env(f"{junk} {good}")) == 3
    assert spec.old.strip() in cache.data[spec.out]
    assert cache.data["", name].endswith(spec.old)


@pytest.mark.parametrize("job", JOBS)
def test_failed_feed_alone_leaves_the_published_list_and_exits_two(job, cache, monkeypatch, url_server):
    spec = JOBS[job]
    url_server.routes["/bad"] = (503, b"", {})
    bad = url_server.http("/bad")
    seed_url(cache, bad, spec.old)
    cache.cache_file(spec.out[1], spec.old, service_id=spec.out[0])
    assert run(job, cache, monkeypatch, spec.env(bad)) == 2
    assert cache.data[spec.out] == spec.old


def test_robots_lines_must_be_directives(cache, monkeypatch, url_server):
    url_server.routes["/robots"] = (200, b"User-agent: *\nDisallow: /a\n<html>\nrandom words\n# comment\n", {})
    url = url_server.http("/robots")
    assert run("robotstxt", cache, monkeypatch, JOBS["robotstxt"].env(url)) == 1
    assert cache.data[SERVICE, "rules.list"] == b"Disallow: /a\nUser-agent: *\n"


def test_robots_purge_ignores_foreign_service_files(cache, monkeypatch):
    spec = JOBS["robotstxt"]
    cache.cache_file("darkvisitors.list", b"User-agent: Bot\n", service_id=SERVICE)
    cache.cache_file("rules.list", spec.old, service_id=SERVICE)
    assert run("robotstxt", cache, monkeypatch, spec.env("")) == 1
    assert (SERVICE, "darkvisitors.list") in cache.data, "the darkvisitors job owns that file"
    assert (SERVICE, "rules.list") not in cache.data

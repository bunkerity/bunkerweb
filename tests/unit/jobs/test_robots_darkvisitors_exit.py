"""robots-txt-darkvisitors: a failing service must not mask a changed one (exit 3 = changed AND failed).

Exit codes are the job protocol: 1 ships the cache and reloads, 2 publishes nothing, 3 does both and records the failure.
"""

import logging
import os
import runpy
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import requests

ROOT = Path(os.environ.get("BW_LISTS_PORT_ROOT", Path(__file__).resolve().parents[3]))
SCRIPT = ROOT / "src/common/core/robotstxt/jobs/robots-txt-darkvisitors.py"
BODY = b"User-agent: AI\nDisallow: /private\n"


class StubJob:
    """The slice of ``Job`` the DarkVisitors job uses, with a configurable cache write failure."""

    def __init__(self, path, fail_cache_for=()):
        self.job_path = path
        self.data = {}
        self.fail_cache_for = fail_cache_for

    def get_cache(self, name, service_id="", **kwargs):
        return None

    def cache_file(self, name, data, service_id="", **kwargs):
        if service_id in self.fail_cache_for:
            return False, "disk full"
        self.data[service_id, name] = data
        return True, ""

    def del_cache(self, name, service_id="", **kwargs):
        self.data.pop((service_id, name), None)
        return True, ""


def response(status):
    resp = requests.Response()
    resp.status_code = status
    resp._content = BODY
    return resp


def run_job(monkeypatch, job, post, services):
    for key in list(os.environ):
        if "ROBOTSTXT" in key or key in ("MULTISITE", "SERVER_NAME"):
            monkeypatch.delenv(key)
    monkeypatch.setenv("MULTISITE", "yes")
    monkeypatch.setenv("SERVER_NAME", " ".join(services))
    for service in services:
        monkeypatch.setenv(f"{service}_USE_ROBOTSTXT", "yes")
        monkeypatch.setenv(f"{service}_ROBOTSTXT_DARKVISITORS_TOKEN", service.split(".")[0])
        monkeypatch.setenv(f"{service}_ROBOTSTXT_DARKVISITORS_AGENT_TYPES", "AI")
    monkeypatch.setattr(requests, "post", post)
    monkeypatch.setitem(sys.modules, "jobs", SimpleNamespace(Job=lambda *args: job))
    monkeypatch.setitem(sys.modules, "logger", SimpleNamespace(getLogger=logging.getLogger))
    with pytest.raises(SystemExit) as result:
        runpy.run_path(str(SCRIPT))
    return result.value.code


def post_for(good):
    def post(url, headers=None, json=None, timeout=None):
        return response(200 if headers["Authorization"] == f"Bearer {good}" else 401)

    return post


@pytest.mark.parametrize("order", [("good.example", "bad.example"), ("bad.example", "good.example")], ids=["good-first", "bad-first"])
def test_a_failing_service_does_not_mask_a_changed_one(tmp_path, monkeypatch, order):
    job = StubJob(tmp_path)
    assert run_job(monkeypatch, job, post_for("good"), order) == 3
    assert ("good.example", "darkvisitors.list") in job.data


def test_a_cache_failure_does_not_mask_a_changed_service(tmp_path, monkeypatch):
    job = StubJob(tmp_path, fail_cache_for=("bad.example",))
    assert run_job(monkeypatch, job, lambda *args, **kwargs: response(200), ("bad.example", "good.example")) == 3
    assert ("good.example", "darkvisitors.list") in job.data


def test_a_failure_alone_still_exits_two(tmp_path, monkeypatch):
    assert run_job(monkeypatch, StubJob(tmp_path), post_for("none"), ("bad.example",)) == 2


def test_a_change_alone_still_exits_one(tmp_path, monkeypatch):
    assert run_job(monkeypatch, StubJob(tmp_path), post_for("good"), ("good.example",)) == 1

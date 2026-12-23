"""Run the real ``mtls/jobs/client-cert.py`` over a real ``Job`` whose directory is temporary and whose rows live in memory."""

import importlib.util
import os
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import jobs
from common_utils import bytes_hash

SCRIPT = Path(__file__).resolve().parents[3] / "src" / "common" / "core" / "mtls" / "jobs" / "client-cert.py"


class Rows:
    """The three job-cache calls ``cache_files`` and ``del_caches`` make."""

    def __init__(self):
        self.rows = {}
        self.error = ""

    def upsert_job_caches(self, entries, *, deletions=()):
        if self.error:
            return self.error
        for entry in entries:
            self.rows[entry["service_id"], entry["file_name"]] = entry["data"]
        for entry in deletions:
            self.rows.pop((entry["service_id"], entry["file_name"]), None)
        return ""

    def get_job_cache_file(self, job_name, file_name, *, service_id="", **kwargs):
        data = self.rows.get((service_id or None, file_name))
        return None if data is None else {"file_name": file_name, "checksum": bytes_hash(data), "data": data}


def make_job(tmp_path):
    job = jobs.Job.__new__(jobs.Job)  # __init__ hardcodes /var/cache/bunkerweb/<plugin>
    job.job_path = tmp_path / "mtls"
    job.job_path.mkdir(parents=True, exist_ok=True)
    job.job_name = "client-cert"
    job.logger = Mock()
    job.db = Rows()
    job.restore_ok = True
    return job


def run_client_cert(monkeypatch, job, env):
    """Execute the script once and return its exit code."""
    for key in list(os.environ):
        if key in ("SERVER_NAME", "MULTISITE") or "MTLS" in key:
            monkeypatch.delenv(key)
    for key, value in {"SERVER_NAME": "app.example alias.example", "MULTISITE": "no", **env}.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(jobs, "CACHE_PATH", job.job_path.parent)
    monkeypatch.setattr(sys, "path", sys.path.copy())
    monkeypatch.setitem(sys.modules, "jobs", SimpleNamespace(Job=lambda *_args, **_kwargs: job))
    spec = importlib.util.spec_from_file_location("bw_client_cert_job", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except SystemExit as stopped:
        return stopped.code
    raise AssertionError("the job did not exit")

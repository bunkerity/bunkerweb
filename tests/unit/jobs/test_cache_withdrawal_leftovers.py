"""A withdrawn key must not stay in the tree the cache push archives (F5-DELCACHE).

`/var/cache/bunkerweb` is archived whole and shipped to every instance. A file moved aside inside it, or a staged temporary, is shipped like any other when
the process dies before the cleanup. The kill model: the fake database snapshots the tree at the moment of the call, and the next run starts from that snapshot.
"""

import os
import tarfile
import time
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock

import pytest

import jobs
from ApiCaller import ApiCaller
from instance_state import is_internal_cache_name
from jobs import Job

KEY = b"-----BEGIN PRIVATE KEY-----\nwithdrawn\n-----END PRIVATE KEY-----\n"
FILES = {"cert.pem": b"certificate", "key.pem": KEY, "fingerprint": b"aa"}
NAMES = tuple(FILES)
SERVICE = "svc.example"
JOB_NAME = "deploy-certificates"


class FakeDb:
    """Rows in a dict; `on_call` sees the call before and after the commit, the way a kill would."""

    def __init__(self, rows, before_commit=None, after_commit=None):
        self.rows = dict(rows)
        self.before_commit = before_commit
        self.after_commit = after_commit

    def upsert_job_caches(self, entries, *, deletions=()):
        if self.before_commit:
            self.before_commit()
        for entry in entries:
            self.rows[(entry["service_id"] or "", entry["file_name"])] = entry["data"]
        for deletion in deletions:
            self.rows.pop((deletion["service_id"] or "", deletion["file_name"]), None)
        if self.after_commit:
            self.after_commit()
        return ""

    def delete_job_cache(self, file_name, *, job_name=None, service_id=None, allow_sensitive=False):
        self.rows.pop((service_id or "", file_name), None)
        return ""

    def get_jobs_cache_files(self, *, with_data=True, job_name="", plugin_id="", data_job_name=""):
        rows = []
        for (service_id, file_name), data in self.rows.items():
            row = {"job_name": JOB_NAME, "service_id": service_id or None, "file_name": file_name, "plugin_id": "certificates"}
            if with_data:
                row["data"] = data
            rows.append(row)
        return rows

    def get_job_cache_file(self, job_name, file_name, *, service_id="", plugin_id="", with_info=False, with_data=True):
        key = (service_id or "", file_name)
        if key not in self.rows:
            return None
        return self.rows[key] if with_data and not with_info else {"file_name": file_name, "data": self.rows[key]}


def _job(root: Path, db, monkeypatch):
    monkeypatch.setattr(jobs, "CACHE_PATH", root)
    instance = Job.__new__(Job)  # __init__ hardcodes /var/cache/bunkerweb/<plugin>
    instance.job_path = root / "certificates"
    instance.job_path.mkdir(parents=True, exist_ok=True)
    instance.job_name = JOB_NAME
    instance.logger = Mock()
    instance.db = db
    instance.restore_ok = True
    return instance


def _seed(job):
    (job.job_path / SERVICE).mkdir(parents=True, exist_ok=True)
    for name, content in FILES.items():
        (job.job_path / SERVICE / name).write_bytes(content)


def _rows():
    return {(SERVICE, name): data for name, data in FILES.items()}


def _snapshot(root: Path):
    return {path.relative_to(root): path.read_bytes() for path in root.rglob("*") if path.is_file()}


def _materialize(snapshot, root: Path):
    for relative, data in snapshot.items():
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)


def _archive_members(directory: Path, *, cache_payload=True):
    """What the push ships: `send_files` on this directory, read back from the captured body. The cache push passes the filter of internal names."""
    sent = {}

    class Capture(ApiCaller):
        def send_to_apis(self, method, url, files=None, data=None, timeout=(5, 10), response=False, write_timeout=None):
            sent["tar"] = files["archive.tar.gz"].read()
            return True, {}

    assert Capture().send_files(directory.as_posix(), "/cache", **({"skip": is_internal_cache_name} if cache_payload else {})) is True
    with tarfile.open(fileobj=BytesIO(sent["tar"]), mode="r:gz") as archive:
        return {member.name: archive.extractfile(member).read() for member in archive.getmembers() if member.isfile()}


def _shipped_key(directory: Path) -> bool:
    return any(KEY in data for data in _archive_members(directory).values())


def _next_run(snapshot, rows, tmp_path, monkeypatch):
    """The state a killed run left on disk and in the database, picked up by a fresh `Job`."""
    root = tmp_path / "after"
    root.mkdir()
    _materialize(snapshot, root)
    job = _job(root, FakeDb(rows), monkeypatch)
    job.reconcile_withdrawals()
    assert job.restore_cache(manual=False) is True
    return job


def test_killed_after_the_files_left_and_before_the_commit(tmp_path, monkeypatch):
    killed = {}
    db = FakeDb(_rows())
    job = _job(tmp_path / "run", db, monkeypatch)
    _seed(job)
    db.before_commit = lambda: killed.update(tree=_snapshot(job.job_path.parent), rows=dict(db.rows))

    assert job.del_caches(NAMES, service_id=SERVICE) == (True, "", list(NAMES))

    after = _next_run(killed["tree"], killed["rows"], tmp_path, monkeypatch)
    names = sorted(path.name for path in after.job_path.rglob("*") if path.is_file())
    assert names == sorted(NAMES), "the row survived the kill, so its file is back and nothing else is left in the tree"
    assert _snapshot(after.job_path / SERVICE) == {Path(name): data for name, data in FILES.items()}


def test_killed_after_the_commit_and_before_the_cleanup(tmp_path, monkeypatch):
    killed = {}
    db = FakeDb(_rows())
    job = _job(tmp_path / "run", db, monkeypatch)
    _seed(job)
    db.after_commit = lambda: killed.update(tree=_snapshot(job.job_path.parent), rows=dict(db.rows))

    assert job.del_caches(NAMES, service_id=SERVICE) == (True, "", list(NAMES))

    assert killed["rows"] == {}
    after = _next_run(killed["tree"], killed["rows"], tmp_path, monkeypatch)
    assert _snapshot(after.job_path) == {}, "the rows are gone, so nothing of the withdrawn service is left"
    assert not _shipped_key(after.job_path.parent), "the archive built from the cache directory holds no withdrawn key"
    assert (after.job_path / SERVICE).exists() is False, "deployed_services() has nothing to rediscover"


@pytest.mark.parametrize("committed", [False, True])
def test_the_tree_at_the_kill_never_holds_the_key_in_a_name_the_push_ships_as_a_leftover(tmp_path, monkeypatch, committed):
    killed = {}
    db = FakeDb(_rows())
    job = _job(tmp_path / "run", db, monkeypatch)
    _seed(job)
    hook = lambda: killed.update(tree=_snapshot(job.job_path.parent))  # noqa: E731
    if committed:
        db.after_commit = hook
    else:
        db.before_commit = hook

    job.del_caches(NAMES, service_id=SERVICE)

    leftovers = [path for path, data in killed["tree"].items() if KEY in data and path.name != "key.pem"]
    assert leftovers == [], f"a copy of the key sits beside the cache entry: {leftovers}"


def test_a_leftover_backup_whose_row_is_gone_is_destroyed_and_its_directory_goes(tmp_path, monkeypatch):
    job = _job(tmp_path, FakeDb({}), monkeypatch)
    (job.job_path / SERVICE).mkdir()
    (job.job_path / SERVICE / ".key.pem.pending-delete").write_bytes(KEY)

    job.reconcile_withdrawals()

    assert _snapshot(job.job_path) == {}
    assert not (job.job_path / SERVICE).exists()


def test_a_leftover_backup_whose_row_exists_is_put_back(tmp_path, monkeypatch):
    job = _job(tmp_path, FakeDb(_rows()), monkeypatch)
    (job.job_path / SERVICE).mkdir()
    (job.job_path / SERVICE / ".key.pem.pending-delete").write_bytes(KEY)

    job.reconcile_withdrawals()

    assert _snapshot(job.job_path) == {Path(SERVICE) / "key.pem": KEY}


def test_a_leftover_backup_never_replaces_a_file_that_is_there(tmp_path, monkeypatch):
    job = _job(tmp_path, FakeDb(_rows()), monkeypatch)
    (job.job_path / SERVICE).mkdir()
    (job.job_path / SERVICE / "key.pem").write_bytes(b"newer")
    (job.job_path / SERVICE / ".key.pem.pending-delete").write_bytes(KEY)

    job.reconcile_withdrawals()

    assert _snapshot(job.job_path) == {Path(SERVICE) / "key.pem": b"newer"}


def test_an_orphaned_staged_temporary_is_removed_and_a_fresh_one_is_kept(tmp_path, monkeypatch):
    job = _job(tmp_path, FakeDb(_rows()), monkeypatch)
    (job.job_path / SERVICE).mkdir()
    old = job.job_path / SERVICE / ".key.pem.abcdefgh.bw-tmp"
    fresh = job.job_path / SERVICE / ".cert.pem.ghijklmn.bw-tmp"
    old.write_bytes(KEY)
    fresh.write_bytes(b"in flight")
    past = time.time() - jobs.ATOMIC_TMP_GRACE_SECONDS - 10
    os.utime(old, (past, past))

    job.reconcile_withdrawals()

    assert not old.exists() and fresh.exists()


def test_the_database_is_not_asked_when_there_is_nothing_to_reconcile(tmp_path, monkeypatch):
    db = Mock()
    job = _job(tmp_path, db, monkeypatch)
    (job.job_path / SERVICE).mkdir()
    (job.job_path / SERVICE / "key.pem").write_bytes(KEY)

    job.reconcile_withdrawals()

    assert db.mock_calls == []


@pytest.mark.parametrize("name", [".key.pem.pending-delete", ".key.pem.abcdefgh.bw-tmp"])
def test_the_archive_never_ships_a_withdrawal_backup_or_a_staged_temporary(tmp_path, name):
    cache = tmp_path / "cache"
    (cache / "certificates" / SERVICE).mkdir(parents=True)
    (cache / "certificates" / SERVICE / "cert.pem").write_bytes(b"certificate")
    (cache / "certificates" / SERVICE / name).write_bytes(KEY)

    assert sorted(_archive_members(cache)) == ["./certificates/" + SERVICE + "/cert.pem"]


def test_a_db_first_deletion_leaves_no_copy_beside_the_cache_entry(tmp_path, monkeypatch):
    killed = {}
    db = FakeDb({("", "list.list"): KEY})
    job = _job(tmp_path / "run", db, monkeypatch)
    (job.job_path / "list.list").write_bytes(KEY)
    db.rows[("", "list.list")] = KEY
    original = db.delete_job_cache
    db.delete_job_cache = lambda *a, **k: (killed.update(tree=_snapshot(job.job_path.parent)), original(*a, **k))[1]

    assert job.del_cache("list.list", db_first=True) == (True, "")

    assert [path for path, data in killed["tree"].items() if KEY in data and path.name != "list.list"] == []


def test_a_plugin_file_that_only_looks_like_a_temporary_is_kept_and_published(tmp_path, monkeypatch):
    """Finding 3: only the exact names this code makes are internal (leading dot, original name, suffix; the staged pattern with its 8 random characters)."""
    kept = ["report.pending-delete", "x.bw-tmp", ".x.bw-tmp", ".x.short.bw-tmp", "key.pem.pending-delete", ".pending-delete", ".x.ABCDEFGH.bw-tmp"]
    job = _job(tmp_path, FakeDb({}), monkeypatch)
    (job.job_path / SERVICE).mkdir()
    for name in kept:
        (job.job_path / SERVICE / name).write_bytes(b"plugin data")
    (job.job_path / SERVICE / ".key.pem.pending-delete").write_bytes(KEY)
    (job.job_path / SERVICE / ".key.pem.abcdefgh.bw-tmp").write_bytes(KEY)

    assert sorted(_archive_members(job.job_path.parent)) == sorted(f"./certificates/{SERVICE}/{name}" for name in kept)

    job.reconcile_withdrawals()  # the backup is judged (no row: destroyed); a plugin file of a lookalike name is never touched
    assert sorted(path.name for path in (job.job_path / SERVICE).iterdir() if path.name not in {".key.pem.abcdefgh.bw-tmp"}) == sorted(kept)


def test_the_filter_applies_to_the_cache_payload_only(tmp_path):
    """Finding 3: a plain-path upload to any other endpoint (a plugin archive) is sent as it is."""
    directory = tmp_path / "plugin"
    directory.mkdir()
    (directory / ".kept.pending-delete").write_bytes(b"x")
    (directory / ".kept.abcdefgh.bw-tmp").write_bytes(b"x")

    assert sorted(_archive_members(directory, cache_payload=False)) == ["./.kept.abcdefgh.bw-tmp", "./.kept.pending-delete"]

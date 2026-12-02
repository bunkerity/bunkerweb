"""A process killed inside a multi-file cache write or withdrawal must never get half of a set copied out for an instance (F6-CACHE, Finding 2).

The kernel releases the publication lock of a killed process, so the next holder can copy the cache before any job start restores it. `repair_interrupted_sets`
runs under the lock before either push path copies the cache; the rows are the truth. The kill model: the fake database and the wrapped steps snapshot the whole
tree and the rows at the chosen point, the next "process" starts from that snapshot, and what it ships is built by the real `ApiCaller.send_files`.
"""

import tarfile
from io import BytesIO
from pathlib import Path
from unittest.mock import Mock

import pytest

import jobs
from ApiCaller import ApiCaller
from common_utils import bytes_hash
from instance_state import is_internal_cache_name
from jobs import CacheRepairError, Job, cache_publication_lock, repair_interrupted_sets

JOB_NAME = "custom-cert"
PLUGIN = "customcert"
SERVICE = "svc.example"
OLD = {"cert.pem": b"old certificate", "key.pem": b"old key"}
NEW = {"cert.pem": b"new certificate", "key.pem": b"new key"}


class FakeDb:
    def __init__(self, rows, *, before_commit=None, after_commit=None):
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

    def get_jobs_cache_files(self, *, with_data=True, job_name="", plugin_id="", data_job_name=""):
        return [{"job_name": JOB_NAME, "service_id": service or None, "file_name": name, "plugin_id": PLUGIN, "checksum": "x"} for (service, name) in self.rows]

    def get_job_cache_file(self, job_name, file_name, *, service_id="", plugin_id="", with_info=False, with_data=True):
        key = (service_id or "", file_name)
        if key not in self.rows:
            return None
        return self.rows[key] if with_data and not with_info else {"file_name": file_name, "data": self.rows[key], "checksum": bytes_hash(self.rows[key])}


def _job(root: Path, db, monkeypatch):
    monkeypatch.setattr(jobs, "CACHE_PATH", root)
    instance = Job.__new__(Job)  # __init__ hardcodes /var/cache/bunkerweb/<plugin>
    instance.job_path = root / PLUGIN
    instance.job_path.mkdir(parents=True, exist_ok=True)
    instance.job_name = JOB_NAME
    instance.logger = Mock()
    instance.db = db
    instance.restore_ok = True
    return instance


def _seed(job, files=OLD, service=SERVICE):
    (job.job_path / service).mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        (job.job_path / service / name).write_bytes(data)


def _rows(files=OLD, service=SERVICE):
    return {(service, name): data for name, data in files.items()}


def _snapshot(root: Path):
    return {path.relative_to(root): path.read_bytes() for path in root.rglob("*") if path.is_file() and not path.name.startswith(".bw-cache-publish")}


def _shipped(root: Path) -> dict:
    """What the cache push would carry from this tree: the real `send_files` with the filter of internal names, read back from the captured body."""
    sent = {}

    class Capture(ApiCaller):
        def send_to_apis(self, method, url, files=None, data=None, timeout=(5, 10), response=False, write_timeout=None):
            sent["tar"] = files["archive.tar.gz"].read()
            return True, {}

    assert Capture().send_files(root.as_posix(), "/cache", skip=is_internal_cache_name) is True
    with tarfile.open(fileobj=BytesIO(sent["tar"]), mode="r:gz") as archive:
        # the publication lock file is reserved (`.bw-` prefix) and the instance's swap skips it: not part of what a job wrote
        return {
            member.name[2:]: archive.extractfile(member).read() for member in archive.getmembers() if member.isfile() and not member.name.startswith("./.bw-")
        }


def _next_process(snapshot, rows, tmp_path, monkeypatch, name="after"):
    """A fresh process over what the killed one left: its tree and its rows, no memory of what the dead process was doing."""
    root = tmp_path / name
    root.mkdir()
    for relative, data in snapshot.items():
        target = root / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    db = FakeDb(rows)
    return _job(root, db, monkeypatch), db


def _push_after_repair(job, db):
    """The two push paths do exactly this: take the lock, repair, then copy."""
    with cache_publication_lock():
        repair_interrupted_sets(db, job.logger)
        return _shipped(job.job_path.parent)


def _whole(shipped: dict, files: dict, service=SERVICE) -> bool:
    return {name.split("/", 2)[2]: data for name, data in shipped.items() if name.startswith(f"{PLUGIN}/{service}/")} == files


# ── del_caches: unlink first, rows after ─────────────────────────────────────────────────────────────────────────────────


def test_killed_after_the_first_unlink_of_a_withdrawal_the_next_push_ships_the_whole_set(tmp_path, monkeypatch):
    killed = {}
    db = FakeDb(_rows())
    job = _job(tmp_path / "run", db, monkeypatch)
    _seed(job)
    real_take_out = jobs._take_out
    calls = []

    def take_out(path):
        kept = real_take_out(path)
        calls.append(path.name)
        if len(calls) == 1:  # killed here: the first file is gone, the second is still there, every row exists
            killed.update(tree=_snapshot(job.job_path.parent), rows=dict(db.rows))
        return kept

    monkeypatch.setattr(jobs, "_take_out", take_out)
    job.del_caches(tuple(OLD), service_id=SERVICE)

    assert sorted(path.name for path in killed["tree"]) == ["key.pem"], "the model: cert.pem is gone, key.pem is still there"
    after, db_after = _next_process(killed["tree"], killed["rows"], tmp_path, monkeypatch)
    assert not _whole(_shipped(after.job_path.parent), OLD), "without the repair the half set is what would be shipped"
    assert _whole(_push_after_repair(after, db_after), OLD)


def test_killed_after_the_last_unlink_of_a_withdrawal_the_next_push_ships_the_whole_set(tmp_path, monkeypatch):
    killed = {}
    db = FakeDb(_rows())
    job = _job(tmp_path / "run", db, monkeypatch)
    _seed(job)
    db.before_commit = lambda: killed.update(tree=_snapshot(job.job_path.parent), rows=dict(db.rows))
    job.del_caches(tuple(OLD), service_id=SERVICE)

    assert killed["tree"] == {}, "the model: every file is gone and every row exists"
    after, db_after = _next_process(killed["tree"], killed["rows"], tmp_path, monkeypatch)
    assert _whole(_push_after_repair(after, db_after), OLD)


def test_killed_after_the_commit_of_a_withdrawal_nothing_of_the_service_is_shipped(tmp_path, monkeypatch):
    killed = {}
    db = FakeDb(_rows())
    job = _job(tmp_path / "run", db, monkeypatch)
    _seed(job)
    db.after_commit = lambda: killed.update(tree=_snapshot(job.job_path.parent), rows=dict(db.rows))
    job.del_caches(tuple(OLD), service_id=SERVICE)

    assert killed["rows"] == {}
    after, db_after = _next_process(killed["tree"], killed["rows"], tmp_path, monkeypatch)
    assert _push_after_repair(after, db_after) == {}


# ── cache_files: stage, commit, rename ───────────────────────────────────────────────────────────────────────────────────


def _kill_in_cache_files(tmp_path, monkeypatch, where):
    """Run `cache_files(NEW)` over a stored OLD pair and snapshot the tree and the rows at `where`."""
    killed = {}
    db = FakeDb(_rows())
    job = _job(tmp_path / "run", db, monkeypatch)
    _seed(job)

    def snap():
        killed.update(tree=_snapshot(job.job_path.parent), rows=dict(db.rows))

    if where == "before-commit":
        db.before_commit = snap
    elif where == "after-commit":
        db.after_commit = snap
    elif where == "between-stagings":
        real_stage, count = jobs._stage_file, []

        def stage(target, data):
            count.append(target.name)
            if len(count) == 2:
                snap()
            return real_stage(target, data)

        monkeypatch.setattr(jobs, "_stage_file", stage)
    elif where == "between-renames":
        real_replace, count = jobs.os_replace, []

        def replace(source, target):
            count.append(target.name)
            if len(count) == 2:
                snap()
            real_replace(source, target)

        monkeypatch.setattr(jobs, "os_replace", replace)
    assert job.cache_files(NEW, service_id=SERVICE) == (True, "success")
    assert killed, f"the kill point {where} was never reached"
    return killed


@pytest.mark.parametrize("where", ["between-stagings", "before-commit"])
def test_killed_before_the_commit_of_a_set_the_next_push_ships_the_previous_set(tmp_path, monkeypatch, where):
    killed = _kill_in_cache_files(tmp_path, monkeypatch, where)

    assert killed["rows"] == _rows(OLD), "the model: the rows are still the previous set"
    assert any(path.name.endswith(".bw-tmp") for path in killed["tree"]), "the model: staged files are on disk"
    after, db_after = _next_process(killed["tree"], killed["rows"], tmp_path, monkeypatch)
    shipped = _push_after_repair(after, db_after)
    assert _whole(shipped, OLD)
    assert not [name for name in _snapshot(after.job_path.parent) if name.name.endswith(".bw-tmp")], "the orphans are removed from the tree, not only filtered"


def test_killed_after_the_commit_of_a_set_before_any_rename_the_next_push_ships_the_new_set(tmp_path, monkeypatch):
    killed = _kill_in_cache_files(tmp_path, monkeypatch, "after-commit")

    assert killed["rows"] == _rows(NEW), "the model: the rows are the new set"
    assert {path.name: data for path, data in killed["tree"].items() if not path.name.startswith(".")} == OLD, "the model: the files are still the old set"
    after, db_after = _next_process(killed["tree"], killed["rows"], tmp_path, monkeypatch)
    assert _whole(_push_after_repair(after, db_after), NEW)
    assert not [path for path in _snapshot(after.job_path.parent) if path.name.endswith(".bw-tmp")]


def test_killed_between_the_two_renames_of_a_set_the_next_push_ships_the_new_set_whole(tmp_path, monkeypatch):
    killed = _kill_in_cache_files(tmp_path, monkeypatch, "between-renames")

    files = {path.name: data for path, data in killed["tree"].items() if not path.name.startswith(".")}
    assert files == {"cert.pem": NEW["cert.pem"], "key.pem": OLD["key.pem"]}, "the model: the new certificate beside the old key"
    after, db_after = _next_process(killed["tree"], killed["rows"], tmp_path, monkeypatch)
    assert not _whole(_shipped(after.job_path.parent), NEW) and not _whole(_shipped(after.job_path.parent), OLD), "without the repair a mixed pair is shipped"
    assert _whole(_push_after_repair(after, db_after), NEW)


def test_a_first_set_killed_before_its_commit_leaves_nothing_to_ship(tmp_path, monkeypatch):
    killed = {}
    db = FakeDb({})
    job = _job(tmp_path / "run", db, monkeypatch)
    db.before_commit = lambda: killed.update(tree=_snapshot(job.job_path.parent), rows=dict(db.rows))
    job.cache_files(NEW, service_id=SERVICE)

    after, db_after = _next_process(killed["tree"], killed["rows"], tmp_path, monkeypatch)
    assert _push_after_repair(after, db_after) == {}
    assert not (after.job_path / SERVICE).exists(), "the emptied service directory goes with its orphans"


# ── the repair itself ────────────────────────────────────────────────────────────────────────────────────────────────────


def test_a_repair_that_cannot_rewrite_a_file_refuses_the_copy_and_keeps_its_marker(tmp_path, monkeypatch):
    job = _job(tmp_path, FakeDb(_rows()), monkeypatch)
    _seed(job, {"key.pem": OLD["key.pem"]})
    staged = job.job_path / SERVICE / ".cert.pem.set.abcdefgh.bw-tmp"
    staged.write_bytes(b"orphan")
    monkeypatch.setattr(jobs, "_write_atomic", Mock(side_effect=OSError("read-only file system")))

    with pytest.raises(CacheRepairError):
        repair_interrupted_sets(job.db, job.logger)

    assert staged.exists(), "the marker stays: the next attempt knows the set is still interrupted"


def test_a_database_that_cannot_list_the_rows_refuses_the_copy(tmp_path, monkeypatch):
    job = _job(tmp_path, Mock(), monkeypatch)
    job.db.get_jobs_cache_files.side_effect = RuntimeError("connection lost")

    with pytest.raises(CacheRepairError) as raised:
        repair_interrupted_sets(job.db, job.logger)

    assert "connection lost" not in str(raised.value), "no driver message"


def test_the_repair_is_a_publication_lock_error_for_the_callers():
    """Both push paths already fail closed on this class: nothing is copied or sent, the push stays owed."""
    assert issubclass(CacheRepairError, jobs.CachePublicationLockError)


def test_rows_of_a_directory_archive_are_never_rewritten_and_a_row_without_a_service_is_a_root_file(tmp_path, monkeypatch):
    """F9-CACHE: a row without a service id is a file of the plugin's root directory and follows the same rule as a service one; a `folder:` or `.tgz` row is a
    directory archive, whichever directory it sits in."""
    rows = {("", "list.list"): b"a", ("", "folder:/y.tgz"): b"d", ("", "root.tgz"): b"e", (SERVICE, "folder:/x.tgz"): b"b", (SERVICE, "bundle.tgz"): b"c"}
    job = _job(tmp_path, FakeDb(rows), monkeypatch)

    assert repair_interrupted_sets(job.db, job.logger) == [f"{PLUGIN}/list.list"]
    assert _snapshot(tmp_path) == {Path(PLUGIN) / "list.list": b"a"}


def test_a_plugin_file_that_looks_like_a_staged_name_is_left_alone(tmp_path, monkeypatch):
    """Only the `.set.` temporaries `cache_files` makes are orphans under the lock: a plain `write_atomic` temporary may be another process's write in flight."""
    job = _job(tmp_path, FakeDb(_rows()), monkeypatch)
    _seed(job)
    in_flight = job.job_path / SERVICE / ".cert.pem.abcdefgh.bw-tmp"
    in_flight.write_bytes(b"in flight")
    lookalike = job.job_path / SERVICE / "x.set.abcdefgh.bw-tmp"
    lookalike.write_bytes(b"plugin data")

    assert repair_interrupted_sets(job.db, job.logger) == []
    assert in_flight.exists() and lookalike.exists()

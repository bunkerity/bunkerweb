"""Four holes left in the repair of interrupted cache sets (F7-CACHE, after F6-CACHE).

The images link `/var/cache/bunkerweb` to `/data/cache` (`src/worker/Dockerfile`, `src/all-in-one/Dockerfile`: `ln -s /data/cache /var/cache/bunkerweb`), and
`cache_restore.checked_cache_path` hands out the RESOLVED spelling. Every test here runs through that layout: a temporary directory holding `data/cache` and
`var/cache/bunkerweb -> data/cache`, with `jobs.CACHE_PATH`, `cache_restore.CACHE_ROOT`/`RESOLVED_CACHE_ROOT` and `jobs.sep` (the root `Job.__init__` builds its path
from) pointed at it, so the real `Job.__init__` lands in the link like it does in the image.
"""

import os
import time
from pathlib import Path
from unittest.mock import Mock

import cache_restore
import jobs
from instance_state import is_internal_cache_name
from jobs import Job, cache_publication_lock, repair_interrupted_sets

from test_cache_interrupted_sets import JOB_NAME, NEW, OLD, PLUGIN, SERVICE, FakeDb, _job, _rows, _seed, _shipped, _snapshot, _whole


class RestoringDb(FakeDb):
    """A `FakeDb` that also answers what a real `Job.__init__` asks: the metadata, and the rows with their data for the restore."""

    job_of: dict = {}

    def get_metadata(self):
        return {"scheduler_first_start": False}

    def get_jobs_cache_files(self, *, with_data=True, job_name="", plugin_id="", data_job_name=""):
        rows = []
        for (service, name), data in self.rows.items():
            row = {
                "job_name": self.job_of.get((service, name), JOB_NAME),
                "service_id": service or None,
                "file_name": name,
                "plugin_id": PLUGIN,
                "checksum": "x",
            }
            if with_data:
                row["data"] = data
            rows.append(row)
        return rows


def _layout(tmp_path, name, monkeypatch):
    """`<name>/var/cache/bunkerweb` is a symlink to `<name>/data/cache`, as in the images. Returns `(link, real)`."""
    base = tmp_path / name
    real = base / "data" / "cache"
    real.mkdir(parents=True)
    link = base / "var" / "cache" / "bunkerweb"
    link.parent.mkdir(parents=True)
    link.symlink_to(real)
    monkeypatch.setattr(jobs, "CACHE_PATH", link)
    monkeypatch.setattr(jobs, "sep", str(base))
    monkeypatch.setattr(cache_restore, "CACHE_ROOT", link)
    monkeypatch.setattr(cache_restore, "RESOLVED_CACHE_ROOT", real)
    return link, real


def _after_kill(killed, tmp_path, monkeypatch, db_class=FakeDb):
    """A fresh process over what the killed one left: the same layout, its tree, its rows."""
    link, real = _layout(tmp_path, "after", monkeypatch)
    for relative, data in killed["tree"].items():
        target = real / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
    db = db_class(killed["rows"])
    return _job(link, db, monkeypatch), db


def _push(job, db):
    """What both push paths do: take the lock, repair, then copy (and the real `send_files` builds the archive)."""
    with cache_publication_lock():
        repair_interrupted_sets(db, job.logger)
        return _shipped(job.job_path.parent)


def _tree(real: Path):
    return _snapshot(real)


def _kill(tmp_path, monkeypatch, where):
    """Run a write or a withdrawal over a stored OLD pair in the symlinked layout and snapshot the real tree and the rows at `where`."""
    link, real = _layout(tmp_path, "run", monkeypatch)
    db = FakeDb(_rows())
    job = _job(link, db, monkeypatch)
    _seed(job)
    killed = {}

    def snap():
        killed.update(tree=_tree(real), rows=dict(db.rows))

    if where == "between-renames":
        real_replace, count = jobs.os_replace, []

        def replace(source, target):
            count.append(target.name)
            if len(count) == 2:
                snap()
            real_replace(source, target)

        monkeypatch.setattr(jobs, "os_replace", replace)
        assert job.cache_files(NEW, service_id=SERVICE) == (True, "success")
    elif where == "first-unlink":
        real_take_out, count = jobs._take_out, []

        def take_out(path):
            kept = real_take_out(path)
            count.append(path.name)
            if len(count) == 1:
                snap()
            return kept

        monkeypatch.setattr(jobs, "_take_out", take_out)
        job.del_caches(tuple(OLD), service_id=SERVICE)
    assert killed, f"the kill point {where} was never reached"
    return killed


# ── finding 1: one spelling of the cache root ────────────────────────────────────────────────────────────────────────────


def test_killed_between_the_two_renames_through_the_image_layout_the_next_push_ships_the_new_set(tmp_path, monkeypatch):
    killed = _kill(tmp_path, monkeypatch, "between-renames")

    files = {path.name: data for path, data in killed["tree"].items() if not path.name.startswith(".")}
    assert files == {"cert.pem": NEW["cert.pem"], "key.pem": OLD["key.pem"]}, "the model: the new certificate beside the old key"
    after, db = _after_kill(killed, tmp_path, monkeypatch)

    shipped = _push(after, db)
    assert _whole(shipped, NEW), "the key was rewritten from its row, the old key is not shipped beside the new certificate"
    assert not [name for name in _tree(after.job_path.parent.resolve()) if name.name.endswith(".bw-tmp")]


def test_killed_after_the_first_unlink_through_the_image_layout_the_next_push_ships_the_whole_set(tmp_path, monkeypatch):
    killed = _kill(tmp_path, monkeypatch, "first-unlink")

    assert sorted(path.name for path in killed["tree"]) == ["key.pem"], "the model: cert.pem is gone, key.pem is still there"
    after, db = _after_kill(killed, tmp_path, monkeypatch)

    assert _whole(_push(after, db), OLD), "cert.pem is rewritten from its row: no ValueError from a path that is not under the unresolved root"


def test_the_repair_reports_the_files_it_rewrote_relative_to_the_cache_root(tmp_path, monkeypatch):
    killed = _kill(tmp_path, monkeypatch, "first-unlink")
    after, db = _after_kill(killed, tmp_path, monkeypatch)

    with cache_publication_lock():
        assert repair_interrupted_sets(db, after.logger) == [f"{PLUGIN}/{SERVICE}/cert.pem"]


# ── finding 2: a marker stays while its target is not the committed row ─────────────────────────────────────────────────


def _failed_second_rename(tmp_path, monkeypatch):
    """`cache_files(NEW)` over a stored OLD pair: the rows commit, the first rename succeeds, the second fails and so does its fallback write."""
    link, real = _layout(tmp_path, "run", monkeypatch)
    db = RestoringDb(_rows())
    job = _job(link, db, monkeypatch)
    _seed(job)
    real_replace, count = jobs.os_replace, []

    def replace(source, target):
        count.append(target.name)
        if len(count) == 2:
            raise OSError("disk gone between the two renames")
        real_replace(source, target)

    with monkeypatch.context() as patched:
        patched.setattr(jobs, "os_replace", replace)
        patched.setattr(jobs, "_write_atomic", Mock(side_effect=OSError("disk gone")))
        ok, _err = job.cache_files(NEW, service_id=SERVICE)
    assert ok is False and db.rows == _rows(NEW), "the model: the set is reported failed and the rows already say the new set"
    return job, db, real


def _markers(real: Path):
    return sorted(path.name for path in real.rglob("*") if path.is_file() and path.name.endswith(".bw-tmp"))


def test_a_marker_whose_target_is_not_the_committed_row_survives_the_failed_write(tmp_path, monkeypatch):
    job, db, real = _failed_second_rename(tmp_path, monkeypatch)

    assert {path.name: path.read_bytes() for path in (real / PLUGIN / SERVICE).iterdir() if not path.name.startswith(".")} == {
        "cert.pem": NEW["cert.pem"],
        "key.pem": OLD["key.pem"],
    }, "the model: the new certificate beside the old key"
    assert len(_markers(real)) == 1 and _markers(real)[0].startswith(".key.pem.set."), "the staged key is the evidence of the unfinished set"


def test_an_ordinary_job_start_then_a_push_ships_the_committed_set_after_a_failed_second_rename(tmp_path, monkeypatch):
    job, db, real = _failed_second_rename(tmp_path, monkeypatch)
    old = time.time() - 2 * 3600  # past ATOMIC_TMP_GRACE_SECONDS: the age-based sweeps would take it for an orphan
    for marker in real.rglob("*.bw-tmp"):
        os.utime(marker, (old, old))
    script = tmp_path / PLUGIN / "jobs" / "other-job.py"
    script.parent.mkdir(parents=True)
    script.write_text("")

    ordinary = Job(Mock(), script, db=db)  # the real __init__: reconcile_withdrawals, then restore_cache and its sweep

    assert ordinary.job_name == "other-job" and ordinary.job_path == job.job_path
    assert len(_markers(real)) == 1, "neither the startup reconcile nor the restore sweep took the unresolved marker"
    assert _whole(_push(ordinary, db), NEW), "the push repairs the key from its row"
    assert _markers(real) == [], "the marker goes once its target is the row"


def test_a_marker_goes_once_its_target_equals_the_committed_row(tmp_path, monkeypatch):
    job, db, real = _failed_second_rename(tmp_path, monkeypatch)
    (real / PLUGIN / SERVICE / "key.pem").write_bytes(NEW["key.pem"])  # the target is settled by hand

    with cache_publication_lock():
        assert repair_interrupted_sets(db, job.logger) == []
    assert _markers(real) == []


# ── finding 3: the restore sweep matches the exact names this code makes ────────────────────────────────────────────────


def test_a_plugin_file_that_only_ends_in_bw_tmp_survives_a_job_start_and_is_published(tmp_path, monkeypatch):
    """A row of ANOTHER job, in a directory none of this job's rows is in: the sweep reaches it (a directory of this job's own rows is skipped whole)."""
    link, real = _layout(tmp_path, "run", monkeypatch)
    other_service = "plugin-owned.example"
    rows = {**_rows(), (other_service, "x.bw-tmp"): b"a plugin's own file"}
    db = RestoringDb(rows)
    db.job_of = {(other_service, "x.bw-tmp"): "another-job"}
    seed = _job(link, db, monkeypatch)
    _seed(seed)
    _seed(seed, {"x.bw-tmp": b"a plugin's own file"}, service=other_service)
    old = time.time() - 2 * 3600
    os.utime(real / PLUGIN / other_service / "x.bw-tmp", (old, old))
    script = tmp_path / PLUGIN / "jobs" / f"{JOB_NAME}.py"
    script.parent.mkdir(parents=True)
    script.write_text("")

    Job(Mock(), script, db=db)  # the real __init__ of the job that owns the other files of this plugin

    assert (real / PLUGIN / other_service / "x.bw-tmp").read_bytes() == b"a plugin's own file", "a row exists for it: the sweep must not call it a temporary"
    assert _shipped(link)[f"{PLUGIN}/{other_service}/x.bw-tmp"] == b"a plugin's own file"


def test_an_old_staged_temporary_of_a_plain_write_is_still_swept_by_a_job_start(tmp_path, monkeypatch):
    link, real = _layout(tmp_path, "run", monkeypatch)
    db = RestoringDb(_rows())
    seed = _job(link, db, monkeypatch)
    _seed(seed)
    orphan = real / PLUGIN / SERVICE / ".cert.pem.abcdefgh.bw-tmp"
    orphan.write_bytes(b"torn")
    old = time.time() - 2 * 3600
    os.utime(orphan, (old, old))
    script = tmp_path / PLUGIN / "jobs" / f"{JOB_NAME}.py"
    script.parent.mkdir(parents=True)
    script.write_text("")

    Job(Mock(), script, db=db)

    assert not orphan.exists() and is_internal_cache_name(orphan.name)

"""A job closes the Database it built when it ends, so MariaDB never logs "Aborted connection" (dev BW-2210, b53a27643 and d4414df88).

The worker runs a job module in-process (``JobExecutor.run``) and drops it afterwards, which turns whatever the job built into
cyclic garbage. The cyclic GC then runs ``Database.__del__`` after it has already cleared the weakrefs a TLS socket needs, so the
COM_QUIT write fails and the server sees the socket vanish. The executor therefore closes, itself and deterministically, every
Database a job built, whatever way the job ends. A Database the job was handed (the worker's own, ``app._worker_db``) stays open,
and the job's own error and exit code reach the caller unchanged.
"""

import importlib.util
import logging
import sys
import threading
from pathlib import Path
from types import SimpleNamespace

import pytest

_EXECUTOR = Path(__file__).resolve().parents[3] / "src" / "worker" / "executor.py"
_spec = importlib.util.spec_from_file_location("bw_worker_executor_closes_databases", _EXECUTOR)
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)
JobExecutor = _mod.JobExecutor

LOGGER = logging.getLogger("exec-closes-databases-test")
LOGGER.addHandler(logging.NullHandler())
LOGGER.setLevel(logging.CRITICAL)

JOB_BODY = """
import logging
import sys
from os import getenv

from Database import Database

LOGGER = logging.getLogger("bw-job-under-test")
DB = Database(LOGGER, sqlalchemy_string=getenv("DATABASE_URI"), log=False)
{tail}
"""


@pytest.fixture
def tracked(tmp_path, monkeypatch, quiet_logger):
    """Record every Database built and every explicit close(), without changing what either does."""
    import Database as database_module

    created, closed, events = [], [], []
    real_init, real_close = database_module.Database.__init__, database_module.Database.close
    lock = threading.Lock()

    def init(self, *args, **kwargs):
        with lock:
            created.append(self)
            events.append(("built", id(self), threading.get_ident()))
        real_init(self, *args, **kwargs)

    def close(self):
        # Database.__del__ also calls close(): only an explicit call counts as the scope's own.
        explicit = sys._getframe(1).f_code.co_name != "__del__"
        with lock:
            if explicit:
                closed.append(self)
                events.append(("close", id(self), threading.get_ident()))
        real_close(self)

    monkeypatch.setattr(database_module.Database, "__init__", init)
    monkeypatch.setattr(database_module.Database, "close", close)
    monkeypatch.setenv("DATABASE_URI", f"sqlite:///{tmp_path / 'job.sqlite3'}")
    monkeypatch.setattr(_mod, "ALLOWED_ROOTS", (tmp_path.resolve(),))
    return SimpleNamespace(
        created=created,
        closed=closed,
        events=events,
        module=database_module,
        logger=quiet_logger,
        new=lambda path: database_module.Database(quiet_logger, sqlalchemy_string=f"sqlite:///{path}", log=False),
    )


def write_job(tmp_path, body, name="work.py"):
    jobs = tmp_path / "jobs"
    jobs.mkdir(exist_ok=True)
    (jobs / name).write_text(body)
    return {"name": name.removesuffix(".py"), "path": str(tmp_path), "file": name}


def is_closed(tracked, database):
    return any(database is c for c in tracked.closed)


@pytest.mark.parametrize(
    ("tail", "expected"),
    [
        ("", 0),
        ("sys.exit(0)", SystemExit),
        ("sys.exit(2)", SystemExit),
        ("raise RuntimeError('job crashed after opening its database')", 2),
        ("raise SystemExit(1)", SystemExit),
    ],
    ids=["returns", "exit-0", "exit-2", "exception", "system-exit"],
)
def test_a_database_the_job_built_is_closed_however_the_job_ends(tmp_path, tracked, tail, expected):
    job = write_job(tmp_path, JOB_BODY.format(tail=tail))
    ex = JobExecutor(LOGGER)

    if expected is SystemExit:
        with pytest.raises(SystemExit):
            ex.run(job)
    else:
        assert ex.run(job) == expected

    assert len(tracked.created) == 1
    assert is_closed(tracked, tracked.created[0])


def test_every_database_a_job_built_is_closed_not_just_the_one_in_a_module_variable(tmp_path, tracked):
    tail = (
        "OTHER = Database(LOGGER, sqlalchemy_string=getenv('DATABASE_URI'), log=False)\n"
        "def main():\n"
        "    local = Database(LOGGER, sqlalchemy_string=getenv('DATABASE_URI'), log=False)\n"
        "    return local\n"
        "main()\n"
    )
    job = write_job(tmp_path, JOB_BODY.format(tail=tail))

    assert JobExecutor(LOGGER).run(job) == 0

    assert len(tracked.created) == 3
    assert all(is_closed(tracked, db) for db in tracked.created)


def test_the_database_a_job_was_handed_is_never_closed(tmp_path, tracked):
    shared = tracked.new(tmp_path / "shared.sqlite3")
    sys.modules["bw_unit_shared_db"] = SimpleNamespace(DB=shared)
    try:
        job = write_job(tmp_path, "from bw_unit_shared_db import DB\nDB.get_metadata()\n")

        assert JobExecutor(LOGGER).run(job) == 0

        assert not is_closed(tracked, shared)
        assert shared.get_metadata() is not None  # still usable
    finally:
        del sys.modules["bw_unit_shared_db"]
        shared.close()


def test_concurrent_jobs_each_close_only_their_own_database(tmp_path, tracked):
    jobs = []
    for index in range(4):
        folder = tmp_path / f"plug{index}"
        folder.mkdir()
        jobs.append(write_job(folder, JOB_BODY.format(tail="import time\ntime.sleep(0.2)")))
    results, errors = [], []

    def run(job):
        try:
            results.append(JobExecutor(LOGGER).run(job))
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=run, args=(job,)) for job in jobs]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert not errors and results == [0, 0, 0, 0]
    assert len(tracked.created) == 4
    assert all(is_closed(tracked, db) for db in tracked.created)
    # every close came from the thread that built the database
    built_in = {event[1]: event[2] for event in tracked.events if event[0] == "built"}
    assert all(built_in[event[1]] == event[2] for event in tracked.events if event[0] == "close")


def test_close_created_databases_restores_the_outer_scope(tmp_path, tracked):
    outer_db = None
    with tracked.module.close_created_databases():
        outer_db = tracked.new(tmp_path / "outer.sqlite3")
        with tracked.module.close_created_databases():
            inner_db = tracked.new(tmp_path / "inner.sqlite3")
        assert is_closed(tracked, inner_db)
        assert not is_closed(tracked, outer_db)
        late = tracked.new(tmp_path / "late.sqlite3")  # built after the inner scope ended: belongs to the outer one again
    assert is_closed(tracked, outer_db) and is_closed(tracked, late)


def test_a_job_error_that_rejects_attribute_writes_keeps_its_own_identity(tmp_path, tracked):
    # A @contextmanager wrapper writes exc.__traceback__ on the way out, which raises FrozenInstanceError instead of the job's error.
    body = (
        "from dataclasses import dataclass\n"
        "from Database import Database\n"
        "@dataclass(frozen=True)\n"
        "class FrozenJobError(Exception):\n"
        "    reason: str = 'frozen'\n"
        "import logging\n"
        "from os import getenv\n"
        "DB = Database(logging.getLogger('job'), sqlalchemy_string=getenv('DATABASE_URI'), log=False)\n"
        "raise FrozenJobError()\n"
    )
    job = write_job(tmp_path, body)
    ex = JobExecutor(LOGGER)

    assert ex.run(job) == 2
    assert "FrozenJobError" in ex.last_error
    assert is_closed(tracked, tracked.created[0])


def test_a_job_exit_code_survives_the_close(tmp_path, tracked):
    job = write_job(tmp_path, JOB_BODY.format(tail="sys.exit(7)"))

    with pytest.raises(SystemExit) as raised:
        JobExecutor(LOGGER).run(job)

    assert raised.value.code == 7
    assert is_closed(tracked, tracked.created[0])


def test_a_fatal_init_exit_closes_the_databases_this_job_already_built(tmp_path, tracked, monkeypatch):
    exits = []
    monkeypatch.setattr(tracked.module, "_exit", exits.append)
    with tracked.module.close_created_databases():
        built = tracked.new(tmp_path / "first.sqlite3")
        tracked.module._exit_closing_created()
        assert exits == [1]
        assert is_closed(tracked, built)


def test_a_fatal_exit_closes_every_active_scope_innermost_first(tmp_path, tracked, monkeypatch):
    monkeypatch.setattr(tracked.module, "_exit", lambda code: None)
    with tracked.module.close_created_databases():
        outer = tracked.new(tmp_path / "outer.sqlite3")
        with tracked.module.close_created_databases():
            inner = tracked.new(tmp_path / "inner.sqlite3")
            tracked.module._exit_closing_created()
    order = [event[1] for event in tracked.events if event[0] == "close"]
    assert order.index(id(inner)) < order.index(id(outer))


def test_a_fatal_exit_without_a_scope_only_exits(tracked, monkeypatch):
    exits = []
    monkeypatch.setattr(tracked.module, "_exit", exits.append)

    tracked.module._exit_closing_created()

    assert exits == [1]
    assert tracked.closed == []

"""A caller can bound how long `Database` retries an unreachable server, whatever DATABASE_RETRY_TIMEOUT says."""

import os
from contextlib import closing
from logging import getLogger
from sqlite3 import connect
from time import sleep

import pytest

import Database as database_module


class Exited(BaseException):
    pass


@pytest.mark.parametrize("replica", [False, True], ids=["alone", "with-read-replica"])
def test_retry_timeout_argument_overrides_the_environment(monkeypatch, tmp_path, replica):
    """With a read replica too: such a caller tries again for the primary, where a fallback would run its jobs and drop their results."""

    def exit_process(code):
        raise Exited(code)

    def refuse_to_wait(seconds):
        raise AssertionError(f"retried after the window closed (sleep {seconds})")

    monkeypatch.setenv("DATABASE_RETRY_TIMEOUT", "3600")
    monkeypatch.setattr(database_module, "_exit", exit_process)
    monkeypatch.setattr(database_module, "sleep", refuse_to_wait)
    monkeypatch.setenv("DATABASE_URI_READONLY", f"sqlite:///{tmp_path}/replica.db" if replica else "")

    # Port 1 refuses at once: a window of 0 is closed by the first failed attempt.
    with pytest.raises(Exited):
        database_module.Database(getLogger("test"), "postgresql://bw:bw@127.0.0.1:1/bw", retry_timeout=0)


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores file permissions")
def test_a_bounded_retry_does_not_settle_for_a_database_that_refuses_writes(monkeypatch, tmp_path):
    """A primary that turned read-only (failover, maintenance): jobs run now would not be saved, so such a caller tries again instead."""

    def exit_process(code):
        raise Exited(code)

    path = tmp_path / "bw.db"
    # A database already in use (WAL): it still answers reads once it refuses writes.
    with closing(connect(path)) as db:
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("CREATE TABLE t (id INT)")
    path.chmod(0o400)
    monkeypatch.setenv("DATABASE_URI_READONLY", "")
    monkeypatch.setattr(database_module, "_exit", exit_process)
    # Outlast the window at the first pause.
    monkeypatch.setattr(database_module, "sleep", lambda seconds: sleep(1.1))

    with pytest.raises(Exited):
        database_module.Database(getLogger("test"), f"sqlite:///{path}", retry_timeout=1)

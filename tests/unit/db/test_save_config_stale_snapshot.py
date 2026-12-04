"""A ``save_config`` built from a stale snapshot must not delete or revert what another save wrote in between.

The UI and the API read a full snapshot of the configuration, edit it, and hand it back to ``save_config`` as
a whole: every ui/api service missing from its ``SERVER_NAME`` is deleted with its settings, custom configs
and job cache. Two overlapping saves therefore lost the service the first one created, and both callers saw
success. The fix is a version token (``get_config_token``) read before the snapshot and checked, under a
write lock, inside the save transaction: a save whose token no longer matches is refused with an error the
caller can retry.

Every interleaving here is driven in a fixed order against a real ``Database``, except ``TestTwoOverlappingSaves``, which
overlaps two real transactions on two connections and is paced by events, not by sleeps.
"""

import json
import subprocess
import sys
import threading
from contextlib import contextmanager
from pathlib import Path

import pytest
from sqlalchemy import event, func, select
from sqlalchemy.exc import OperationalError

from fixtures.seed import (
    add_custom_config_row,
    add_global_value,
    add_jobs_cache_row,
    add_service,
    add_service_setting,
    make_core_plugin,
    make_general_settings,
    session,
)
from model import Custom_configs, Global_values, Jobs, Jobs_cache, Services, Services_settings

pytestmark = pytest.mark.multiengine

STALE = "was modified by another change"
RETRYABLE = "modified by another change"  # what the API matches to answer 409, in both refusals
REPO = Path(__file__).resolve().parents[3]


@pytest.fixture
def seeded(db):
    db.init_tables(
        [make_general_settings(), make_core_plugin("alpha", jobs=[{"name": "alpha-job", "file": "alpha.py", "every": "hour", "reload": False, "async": False}])]
    )
    db.initialize_db("1.7.0", "Docker")
    assert isinstance(db.save_config({"MULTISITE": "yes", "SERVER_NAME": ""}, "api", changed=False), set)
    return db


def _snapshot(db):
    """What the API and the UI do: the version token first, then the full snapshot."""
    token = db.get_config_token()
    return token, db.get_non_default_settings(methods=False, with_drafts=True)


def _with_service(conf, name, mode="keepalive"):
    conf = dict(conf)
    conf[f"{name}_IS_DRAFT"] = "no"
    conf[f"{name}_SERVER_NAME"] = name
    conf[f"{name}_ALPHA_MS"] = mode
    conf["SERVER_NAME"] = " ".join(sorted(set(conf.get("SERVER_NAME", "").split()) | {name}))
    return conf


def _without_service(conf, name):
    conf = {key: value for key, value in conf.items() if not key.startswith(f"{name}_")}
    conf["SERVER_NAME"] = " ".join(service for service in conf["SERVER_NAME"].split() if service != name)
    return conf


def _save(db, conf, token, method="api"):
    return db.save_config(conf, method, changed=True, config_token=token)


def _create(db, name, mode="keepalive"):
    """A complete read-modify-write of one caller, as the API does it."""
    token, conf = _snapshot(db)
    ret = _save(db, _with_service(conf, name, mode), token)
    assert isinstance(ret, set), ret
    with session(db) as s:
        s.add(Jobs_cache(job_name="alpha-job", service_id=name, file_name="cache.txt", data=b"x", checksum="sum"))
    add_custom_config_row(db, service_id=name, type="http", name=f"cc-{name}", method="api")


def _count(db, model, **filters):
    with session(db) as s:
        return s.scalar(select(func.count()).select_from(model).filter_by(**filters))


def _alpha_ms(db, service):
    with session(db) as s:
        row = s.scalars(select(Services_settings).filter_by(service_id=service, setting_id="ALPHA_MS")).first()
        return None if row is None else row.value


def _rows_of(db, service):
    return {
        "service": _count(db, Services, id=service),
        "settings": _count(db, Services_settings, service_id=service),
        "custom_configs": _count(db, Custom_configs, service_id=service),
        "job_cache": _count(db, Jobs_cache, service_id=service),
    }


class TestStaleSnapshotIsRefused:
    def test_a_save_older_than_a_create_does_not_delete_the_new_service(self, seeded):
        _create(seeded, "base.test")
        token_a, conf_a = _snapshot(seeded)  # save A starts here ...
        _create(seeded, "late.test")  # ... save B creates a service and commits
        before = _rows_of(seeded, "late.test")
        assert all(count >= 1 for count in before.values()), before

        conf_a["base.test_ALPHA_MS"] = "changed-by-a"
        ret = _save(seeded, conf_a, token_a)  # ... save A lands on top of it

        assert isinstance(ret, str) and STALE in ret, ret
        assert _rows_of(seeded, "late.test") == before
        assert _alpha_ms(seeded, "base.test") == "keepalive"

    def test_the_reverse_order_refuses_the_other_save(self, seeded):
        _create(seeded, "base.test")
        token_a, conf_a = _snapshot(seeded)
        token_b, conf_b = _snapshot(seeded)  # both read the same state

        assert isinstance(_save(seeded, _with_service(conf_b, "from-b.test"), token_b), set)  # B lands first
        ret = _save(seeded, _with_service(conf_a, "from-a.test"), token_a)  # A is the stale one

        assert isinstance(ret, str) and STALE in ret, ret
        assert _count(seeded, Services, id="from-b.test") == 1
        assert _count(seeded, Services, id="from-a.test") == 0

        # the refused caller rereads and its change then applies on top of the current state
        token, conf = _snapshot(seeded)
        assert isinstance(_save(seeded, _with_service(conf, "from-a.test"), token), set)
        assert {s for s in seeded.get_non_default_settings(methods=False, with_drafts=True)["SERVER_NAME"].split()} == {
            "base.test",
            "from-a.test",
            "from-b.test",
        }

    def test_a_stale_save_does_not_revert_a_setting_another_save_changed(self, seeded):
        _create(seeded, "base.test")
        _create(seeded, "other.test")
        token_a, conf_a = _snapshot(seeded)
        token_b, conf_b = _snapshot(seeded)
        conf_b["base.test_ALPHA_MS"] = "set-by-b"
        assert isinstance(_save(seeded, conf_b, token_b), set)

        conf_a["other.test_ALPHA_MS"] = "set-by-a"  # a change of a different service, built on the old values
        ret = _save(seeded, conf_a, token_a)

        assert isinstance(ret, str) and STALE in ret, ret
        assert _alpha_ms(seeded, "base.test") == "set-by-b"
        assert _alpha_ms(seeded, "other.test") == "keepalive"

    def test_a_draft_flipped_in_between_is_not_reverted(self, seeded):
        _create(seeded, "base.test")
        token_a, conf_a = _snapshot(seeded)
        token_b, conf_b = _snapshot(seeded)
        conf_b["base.test_IS_DRAFT"] = "yes"
        assert isinstance(_save(seeded, conf_b, token_b), set)

        assert STALE in _save(seeded, conf_a, token_a)
        with session(seeded) as s:
            assert s.get(Services, "base.test").is_draft is True

    def test_the_token_is_compared_after_the_write_lock_is_taken(self, seeded, quiet_logger, monkeypatch):
        """A writer that commits while this save waits for the lock must still be seen."""
        from Database import Database

        _create(seeded, "base.test")
        token_a, conf_a = _snapshot(seeded)  # A's token is current when A starts its transaction
        other = Database(quiet_logger, sqlalchemy_string=seeded.database_uri, log=False)
        original_lock = seeded._lock_config_writes

        def lock_after_b_commits(session_):
            token_b, conf_b = _snapshot(other)
            assert isinstance(_save(other, _with_service(conf_b, "late.test"), token_b), set)
            return original_lock(session_)

        monkeypatch.setattr(seeded, "_lock_config_writes", lock_after_b_commits)
        try:
            ret = _save(seeded, conf_a, token_a)
        finally:
            other.close()

        assert isinstance(ret, str) and STALE in ret, ret
        assert _count(seeded, Services, id="late.test") == 1


class TestCurrentSavesStillApply:
    def test_a_deliberate_delete_by_the_same_caller_still_deletes_everything(self, seeded):
        _create(seeded, "base.test")
        _create(seeded, "gone.test")
        token, conf = _snapshot(seeded)

        ret = _save(seeded, _without_service(conf, "gone.test"), token)

        assert isinstance(ret, set), ret
        assert _rows_of(seeded, "gone.test") == {"service": 0, "settings": 0, "custom_configs": 0, "job_cache": 0}
        assert _rows_of(seeded, "base.test")["service"] == 1

    def test_a_save_with_no_token_keeps_its_deliberate_full_replacement_behaviour(self, seeded):
        """The scheduler, autoconf, bwcli and restores send no token: they still replace what they own."""
        _create(seeded, "base.test")
        _create(seeded, "gone.test")
        _, conf = _snapshot(seeded)

        assert isinstance(seeded.save_config(_without_service(conf, "gone.test"), "api", changed=True), set)
        assert _count(seeded, Services, id="gone.test") == 0

    def test_a_change_the_save_does_not_depend_on_leaves_the_token_valid(self, seeded):
        """Custom configs, job cache and rows of other owners are not read from the snapshot: no false conflict."""
        _create(seeded, "base.test")
        token, conf = _snapshot(seeded)
        add_custom_config_row(seeded, service_id="base.test", type="http", name="added-later", method="api")
        add_jobs_cache_row(seeded, job_name="alpha-job", service_id="base.test", file_name="later.txt")
        add_service(seeded, "auto.test", method="autoconf")
        add_service_setting(seeded, service_id="auto.test", setting_id="ALPHA_MS", value="x", method="autoconf")

        conf["base.test_ALPHA_MS"] = "edited"
        ret = _save(seeded, conf, token)

        assert isinstance(ret, set), ret
        assert _alpha_ms(seeded, "base.test") == "edited"
        assert _count(seeded, Services, id="auto.test") == 1
        assert _count(seeded, Custom_configs, service_id="base.test", name="added-later") == 1

    def test_sequential_saves_each_with_a_fresh_token_all_apply(self, seeded):
        for name in ("a.test", "b.test", "c.test"):
            _create(seeded, name)
        _, conf = _snapshot(seeded)
        assert set(conf["SERVER_NAME"].split()) == {"a.test", "b.test", "c.test"}
        assert _count(seeded, Jobs, name="alpha-job") == 1

    def test_a_refused_save_writes_nothing_and_holds_no_lock(self, seeded):
        _create(seeded, "base.test")
        token_a, conf_a = _snapshot(seeded)
        _create(seeded, "late.test")
        assert STALE in _save(seeded, _with_service(conf_a, "x.test"), token_a)
        # the next save proceeds at once: nothing is left locked by the refused one
        token, conf = _snapshot(seeded)
        assert isinstance(_save(seeded, _with_service(conf, "x.test"), token), set)
        assert _count(seeded, Services, id="x.test") == 1

    def test_a_read_only_database_still_reports_read_only(self, seeded):
        token, conf = _snapshot(seeded)
        seeded.readonly = True
        assert seeded.save_config(conf, "api", changed=True, config_token=token) == "The database is read-only, the changes will not be saved"
        seeded.readonly = False


class _FakeDriverError(Exception):
    """What a driver puts in ``OperationalError.orig``: PyMySQL ``args[0]`` is the error code, psycopg has ``sqlstate``."""

    def __init__(self, *args, sqlstate=None):
        super().__init__(*args)
        self.sqlstate = sqlstate


MARIADB_READ_ONLY = _FakeDriverError(1290, "The MariaDB server is running with the --read-only option so it cannot execute this statement")
LOCK_CONFLICTS = {
    "mariadb lock wait timeout": _FakeDriverError(1205, "Lock wait timeout exceeded; try restarting transaction"),
    "mariadb deadlock": _FakeDriverError(1213, "Deadlock found when trying to get lock; try restarting transaction"),
    "postgresql lock not available": _FakeDriverError("canceling statement due to lock timeout", sqlstate="55P03"),
    "postgresql deadlock": _FakeDriverError("deadlock detected", sqlstate="40P01"),
    "sqlite busy": _FakeDriverError("database is locked"),
}


def _operational_error(orig):
    return OperationalError("SELECT bw_metadata.id FROM bw_metadata WHERE id = 1 FOR UPDATE", {}, orig)


class TestLockErrors:
    @pytest.mark.parametrize("name", list(LOCK_CONFLICTS))
    def test_a_lock_conflict_is_a_retryable_refusal_and_writes_nothing(self, seeded, monkeypatch, name):
        _create(seeded, "base.test")
        token, conf = _snapshot(seeded)

        def busy(session_):
            raise _operational_error(LOCK_CONFLICTS[name])

        monkeypatch.setattr(seeded, "_lock_config_writes", busy)
        ret = _save(seeded, _with_service(conf, "x.test"), token)

        assert isinstance(ret, str) and RETRYABLE in ret and "Try again" in ret, ret
        assert _count(seeded, Services, id="x.test") == 0
        assert seeded.readonly is False

    def test_a_read_only_primary_ends_as_for_a_save_without_token(self, seeded, monkeypatch):
        """The lock statement must not hide a read-only primary: ``_db_session`` flips ``readonly`` and falls back."""
        _create(seeded, "base.test")
        token, conf = _snapshot(seeded)
        monkeypatch.setattr(seeded, "retry_connection", lambda *args, **kwargs: None)  # no second server to fall back to

        def refuse(*args, **kwargs):
            raise _operational_error(MARIADB_READ_ONLY)

        def outcome(**kwargs):
            seeded.readonly = False
            try:
                result = seeded.save_config({"ALPHA_MS": "x"}, "api", changed=True, partial=True, **kwargs)
            except OperationalError as e:
                result = f"raised {e.orig.args[0]}"
            return result, seeded.readonly

        with monkeypatch.context() as patch:
            patch.setattr(seeded, "_layer_over_stored_global_values", refuse)  # the first statement of a save with no token
            untokened = outcome()
        with monkeypatch.context() as patch:
            patch.setattr(seeded, "_lock_config_writes", refuse)
            tokened = outcome(config_token=token)

        assert untokened == ("raised 1290", True), untokened
        assert tokened == untokened
        assert RETRYABLE not in str(tokened)

    @pytest.mark.parametrize("name", ["mariadb connection lost", "plain error"])
    def test_other_database_errors_propagate(self, seeded, monkeypatch, name):
        token, conf = _snapshot(seeded)
        error = _operational_error(_FakeDriverError(2013, "Lost connection to MySQL server during query") if "connection" in name else _FakeDriverError("boom"))

        def refuse(session_):
            raise error

        monkeypatch.setattr(seeded, "_lock_config_writes", refuse)
        with pytest.raises(OperationalError):
            _save(seeded, _with_service(conf, "x.test"), token)

    def test_a_missing_metadata_row_is_a_retryable_refusal(self, seeded, monkeypatch):
        """Without the row, ``FOR UPDATE`` locks nothing: refuse instead of comparing unprotected."""
        token, conf = _snapshot(seeded)
        monkeypatch.setattr(seeded, "_lock_config_writes", lambda session_: False)

        ret = _save(seeded, _with_service(conf, "x.test"), token)

        assert isinstance(ret, str) and RETRYABLE in ret and "Try again" in ret, ret
        assert _count(seeded, Services, id="x.test") == 0


WAIT = 60  # seconds, an upper bound only: every wait below is released by an event, never by the clock
BLOCKED_GRACE = 2  # seconds a save is given to show it is blocked behind another one's lock, before that one is released


def _wait_for(event, what, *threads):
    """Wait for ``event``, and fail with a message instead of hanging when a thread died or nothing happened."""
    waited = 0.0
    while not event.wait(0.1):
        waited += 0.1
        if not all(thread.is_alive() for thread in threads) or waited > WAIT:
            pytest.fail(f"gave up waiting for {what}")


class TestTwoOverlappingSaves:
    def test_the_write_lock_makes_a_second_save_wait_then_refuse(self, seeded, quiet_logger):
        """Two real transactions: A is paused between its token compare and its writes, B starts with the same token.

        Without the lock B passes its own compare while A has not written yet, and both succeed: B then overwrites
        the state A built on (here the service A created is the only one that must survive).
        """
        from Database import Database

        _create(seeded, "base.test")
        token_a, conf_a = _snapshot(seeded)
        token_b, conf_b = _snapshot(seeded)  # both callers read the same state
        other = Database(quiet_logger, sqlalchemy_string=seeded.database_uri, log=False)

        a_paused, b_at_lock, release_a = threading.Event(), threading.Event(), threading.Event()
        results, errors = {}, {}
        compare = seeded._config_token_of
        take_lock_b = other._lock_config_writes

        def compare_then_pause(session_):  # A: after the lock and the compare, before any write
            current = compare(session_)
            a_paused.set()
            if not release_a.wait(WAIT):
                raise AssertionError("A was never released")
            return current

        def lock_then_signal(session_):  # B: tell the test it is about to ask for the lock
            b_at_lock.set()
            return take_lock_b(session_)

        seeded._config_token_of = compare_then_pause
        other._lock_config_writes = lock_then_signal

        def run(name, db, conf, token, service):
            try:
                results[name] = _save(db, _with_service(conf, service), token)
            except BaseException as e:  # reported by the test, a dead thread must not hang it
                errors[name] = e

        thread_a = threading.Thread(target=run, args=("A", seeded, conf_a, token_a, "from-a.test"), daemon=True)
        thread_b = threading.Thread(target=run, args=("B", other, conf_b, token_b, "from-b.test"), daemon=True)
        try:
            thread_a.start()
            _wait_for(a_paused, "A to pass its compare", thread_a)
            thread_b.start()
            _wait_for(b_at_lock, "B to ask for the lock", thread_b)
        finally:
            release_a.set()  # B has asked for the lock (and waits for it, or was refused): let A write and commit
            thread_a.join(WAIT)
            thread_b.join(WAIT)
            seeded._config_token_of = compare
            other.close()

        assert not thread_a.is_alive() and not thread_b.is_alive(), "a save never finished"
        assert not errors, errors
        assert isinstance(results["A"], set), results["A"]
        assert isinstance(results["B"], str) and STALE in results["B"], f"B was not refused: {results['B']!r}"
        services = set(seeded.get_non_default_settings(methods=False, with_drafts=True)["SERVER_NAME"].split())
        assert services == {"base.test", "from-a.test"}, services  # no service lost, B's change was not half applied


GLOBAL_KEY = "ALPHA_GLOBAL"  # a global setting of the seeded plugin, default "def"


def _patch_global(db, value):
    """What ``PATCH /global_settings`` does: a partial save of the posted keys, no token."""
    return db.save_config({GLOBAL_KEY: value}, "api", changed=True, skip_service_management=True, partial=True)


def _global_value(db):
    with session(db) as s:
        row = s.scalars(select(Global_values).filter_by(setting_id="ALPHA_GLOBAL")).first()
        return None if row is None else row.value


class TestPartialSaveAgainstTokenedSave:
    """``PATCH /global_settings`` sends no token and writes only the posted keys, yet the token covers global values.

    Which orders each engine can interleave:

    * partial save committed before the tokened save asks for the lock (all engines): the compare, made after the lock,
      sees it and refuses the tokened save, so its snapshot never overwrites the patched key.
    * partial save inside the window, after the tokened save's compare and before its commit:
      SQLite cannot, the lock statement takes the database-wide write lock, so the partial save's first write waits
      (or, once the tokened save has committed, restarts on the new state) and lands after it.
      PostgreSQL, MariaDB and MySQL can: the lock is a row lock on ``bw_metadata`` that the partial save does not
      touch, so it commits in the window, and the tokened save then reads that row (READ COMMITTED) and rewrites or
      deletes it from its older snapshot, unless the partial save takes the same lock first.
    """

    def test_a_partial_save_after_the_token_read_makes_the_tokened_save_stale(self, seeded):
        _create(seeded, "base.test")
        token, conf = _snapshot(seeded)

        assert isinstance(_patch_global(seeded, "patched"), set)  # the PATCH commits between token read and save
        conf["base.test_ALPHA_MS"] = "edited-by-a"
        ret = _save(seeded, conf, token)

        assert isinstance(ret, str) and STALE in ret, ret
        assert _global_value(seeded) == "patched"
        assert _alpha_ms(seeded, "base.test") == "keepalive"

    def test_a_partial_save_committed_while_the_tokened_save_asks_for_the_lock_makes_it_stale(self, seeded, quiet_logger, monkeypatch):
        from Database import Database

        _create(seeded, "base.test")
        token, conf = _snapshot(seeded)
        other = Database(quiet_logger, sqlalchemy_string=seeded.database_uri, log=False)
        original_lock = seeded._lock_config_writes

        def lock_after_the_patch_commits(session_):
            assert isinstance(_patch_global(other, "patched"), set)
            return original_lock(session_)

        monkeypatch.setattr(seeded, "_lock_config_writes", lock_after_the_patch_commits)
        try:
            ret = _save(seeded, conf, token)
        finally:
            other.close()

        assert isinstance(ret, str) and STALE in ret, ret
        assert _global_value(seeded) == "patched"

    @pytest.mark.parametrize("stored_before", [False, True], ids=["key-not-in-snapshot", "key-in-snapshot"])
    def test_a_partial_save_inside_the_tokened_save_window_is_not_reverted(self, seeded, quiet_logger, stored_before):
        """A is paused after its compare, B (the PATCH) is started: whatever order the engine lets them run in, a PATCH
        that answered success must still hold, and a PATCH that did not must have left nothing behind."""
        from Database import Database

        _create(seeded, "base.test")
        if stored_before:
            assert isinstance(_patch_global(seeded, "before"), set)
        token_a, conf_a = _snapshot(seeded)
        assert conf_a.get(GLOBAL_KEY) == ("before" if stored_before else None)
        conf_a["base.test_ALPHA_MS"] = "edited-by-a"
        other = Database(quiet_logger, sqlalchemy_string=seeded.database_uri, log=False)

        a_paused, release_a, b_done = threading.Event(), threading.Event(), threading.Event()
        results, errors = {}, {}
        compare = seeded._config_token_of
        b_blocked = False

        def compare_then_pause(session_):  # A: after the lock and the compare, before any write
            current = compare(session_)
            a_paused.set()
            if not release_a.wait(WAIT):
                raise AssertionError("A was never released")
            return current

        seeded._config_token_of = compare_then_pause

        def run(name, call):
            try:
                results[name] = call()
            except BaseException as e:  # reported by the test, a dead thread must not hang it
                errors[name] = e
            finally:
                if name == "B":
                    b_done.set()

        thread_a = threading.Thread(target=run, args=("A", lambda: _save(seeded, conf_a, token_a)), daemon=True)
        thread_b = threading.Thread(target=run, args=("B", lambda: _patch_global(other, "patched")), daemon=True)
        try:
            thread_a.start()
            _wait_for(a_paused, "A to pass its compare", thread_a)
            thread_b.start()
            # B either commits at once (it takes no lock A holds) or blocks behind A's lock: both are legitimate, so
            # give it a moment to show which, then let A go. The outcome is asserted, not the order.
            b_blocked = not b_done.wait(BLOCKED_GRACE)
        finally:
            release_a.set()
            thread_a.join(WAIT)
            thread_b.join(WAIT)
            seeded._config_token_of = compare
            other.close()

        assert not thread_a.is_alive() and not thread_b.is_alive(), "a save never finished"
        assert not errors, errors
        assert isinstance(results["A"], set), results["A"]
        if seeded.sql_engine.dialect.name == "sqlite":
            assert b_blocked, "the PATCH committed inside the window of a save that holds the database-wide write lock"
        patched = isinstance(results["B"], set)
        assert (_global_value(seeded) == "patched") is patched, (results["B"], _global_value(seeded))
        assert _alpha_ms(seeded, "base.test") == "edited-by-a"


@contextmanager
def _fail_first(db, match, orig, only_when=lambda: True):
    """Make the first statement that contains ``match`` fail like the driver would, as a lock conflict or any other error."""
    fired = []

    def hook(conn, cursor, statement, parameters, context, executemany):
        if not fired and match in statement.upper() and only_when():
            fired.append(True)
            raise _operational_error(orig)

    event.listen(db.sql_engine, "before_cursor_execute", hook)
    try:
        yield fired
    finally:
        event.remove(db.sql_engine, "before_cursor_execute", hook)


@pytest.fixture
def fallback_available(seeded, monkeypatch):
    """A read-only fallback URI exists, as with ``DATABASE_URI_READONLY``: ``_db_session`` would switch to it on a connection failure."""
    seeded.database_uri_readonly = seeded.database_uri
    calls = []
    monkeypatch.setattr(seeded, "retry_connection", lambda *args, **kwargs: calls.append((args, kwargs)))
    return calls


class TestLockConflictsInsideTheSave:
    """A deadlock or lock wait timeout raised after the lock was taken is the same refusal as one raised by the lock statement."""

    @pytest.mark.parametrize("name", list(LOCK_CONFLICTS))
    def test_a_tokened_save_hit_by_a_lock_conflict_is_a_retryable_refusal_and_writes_nothing(self, seeded, fallback_available, name):
        _create(seeded, "base.test")
        _create(seeded, "gone.test")
        before = _rows_of(seeded, "gone.test")
        token, conf = _snapshot(seeded)

        with _fail_first(seeded, "DELETE FROM", LOCK_CONFLICTS[name]) as fired:
            ret = _save(seeded, _without_service(conf, "gone.test"), token)

        assert fired, "the save never reached a delete"
        assert isinstance(ret, str) and RETRYABLE in ret and "Try again" in ret, ret
        assert _rows_of(seeded, "gone.test") == before
        assert seeded.readonly is False
        assert fallback_available == [], "a lock conflict switched the database to the read-only fallback"
        token, conf = _snapshot(seeded)  # the retry the caller makes applies
        assert isinstance(_save(seeded, _without_service(conf, "gone.test"), token), set)
        assert _rows_of(seeded, "gone.test")["service"] == 0

    @pytest.mark.parametrize("name", list(LOCK_CONFLICTS))
    def test_a_partial_save_hit_by_a_lock_conflict_is_a_retryable_refusal_and_writes_nothing(self, seeded, fallback_available, name):
        with _fail_first(seeded, "INSERT INTO BW_GLOBAL_VALUES", LOCK_CONFLICTS[name]) as fired:
            ret = _patch_global(seeded, "patched")

        assert fired, "the save never reached its insert"
        assert isinstance(ret, str) and RETRYABLE in ret and "Try again" in ret, ret
        assert _global_value(seeded) is None
        assert seeded.readonly is False
        assert fallback_available == []

    @pytest.mark.parametrize("name", list(LOCK_CONFLICTS))
    def test_a_lock_conflict_in_the_slot_recheck_twice_is_a_retryable_refusal(self, db, monkeypatch, name):
        """The recheck of the slot rows fails on the recompute too: the refusal, not the driver text, reaches the caller."""
        slot = {"context": "multisite", "help": "h", "label": "L", "regex": "^.*$", "type": "text"}
        plugin = make_core_plugin(
            "slotted",
            settings={
                "SLOTTED_URL": {**slot, "default": "/", "multiple": "slot"},
                "SLOTTED_HOST": {**slot, "default": "", "multiple": "slot"},
                "USE_TEMPLATE": {**slot, "default": "", "multiple": None},
            },
        )
        for key, setting in plugin["settings"].items():
            setting["id"] = key.lower().replace("_", "-")
            if setting["multiple"] is None:
                del setting["multiple"]
        db.init_tables([make_general_settings(), plugin])
        db.initialize_db("1.7.0", "Docker")
        add_global_value(db, setting_id="SLOTTED_URL", value="/app", method="ui", suffix=1)
        add_global_value(db, setting_id="SLOTTED_HOST", value="http://h", method="ui", suffix=1)
        calls = []

        def busy(*args, **kwargs):
            calls.append(True)
            raise _operational_error(LOCK_CONFLICTS[name])

        monkeypatch.setattr(db, "_read_global_rows_locked", busy)
        ret = db.save_config({"SLOTTED_URL_1": "/"}, "api", changed=True, skip_service_management=True, partial=True)

        assert len(calls) == 2, f"the save did not recheck, recompute and recheck: {ret}"
        assert isinstance(ret, str) and RETRYABLE in ret and "Try again" in ret, ret
        with session(db) as s:
            assert s.scalars(select(Global_values).filter_by(setting_id="SLOTTED_URL", suffix=1)).one().value == "/app"
        assert db.readonly is False

    @pytest.mark.parametrize("name", list(LOCK_CONFLICTS))
    def test_a_tokened_rename_hit_by_a_lock_conflict_is_a_retryable_refusal_and_writes_nothing(self, seeded, fallback_available, name):
        _create(seeded, "old.test")
        token, conf = _snapshot(seeded)
        renamed = _with_service(_without_service(conf, "old.test"), "new.test")

        with _fail_first(seeded, "UPDATE BW_SERVICES SET", LOCK_CONFLICTS[name]) as fired:
            ret = seeded.save_config(renamed, "api", changed=True, rename=("old.test", "new.test"), config_token=token)

        assert fired, "the save never reached the rename"
        assert isinstance(ret, str) and RETRYABLE in ret and "Try again" in ret, ret
        assert "Lock wait" not in ret and "deadlock" not in ret.lower(), "the raw driver text reached the caller"
        assert _rows_of(seeded, "old.test")["service"] == 1
        assert _rows_of(seeded, "new.test")["service"] == 0
        assert fallback_available == []

    def test_a_lock_conflict_is_read_on_the_driver_error_not_on_the_bound_values(self, seeded):
        """SQLAlchemy puts the SQL parameters in ``str(error)``: a value that reads "database is locked" is not a lock conflict."""
        value = {"value": "database is locked"}
        assert seeded._is_lock_conflict(OperationalError("INSERT INTO bw_global_values", value, _FakeDriverError("boom"))) is False
        assert seeded._is_lock_conflict(OperationalError("INSERT INTO bw_global_values", value, _FakeDriverError("database is locked"))) is True

    @pytest.mark.parametrize("name", ["mariadb connection lost", "plain error"])
    def test_other_errors_after_the_lock_still_propagate(self, seeded, fallback_available, name):
        _create(seeded, "gone.test")
        token, conf = _snapshot(seeded)
        error = _FakeDriverError(2013, "Lost connection to MySQL server during query") if "connection" in name else _FakeDriverError("boom")

        with _fail_first(seeded, "DELETE FROM", error):
            with pytest.raises(OperationalError):
                _save(seeded, _without_service(conf, "gone.test"), token)

        assert _count(seeded, Services, id="gone.test") == 1

    def test_a_read_only_primary_after_the_lock_still_switches_to_the_fallback(self, seeded, fallback_available):
        _create(seeded, "gone.test")
        token, conf = _snapshot(seeded)

        with _fail_first(seeded, "DELETE FROM", MARIADB_READ_ONLY):
            with pytest.raises(OperationalError):
                _save(seeded, _without_service(conf, "gone.test"), token)

        assert seeded.readonly is True
        assert fallback_available, "the read-only fallback was not tried"

    def test_a_save_without_token_or_partial_keeps_raising_a_lock_conflict(self, seeded, fallback_available):
        """The scheduler, autoconf and bwcli send neither: their callers retry or fail as before."""
        _create(seeded, "gone.test")
        _, conf = _snapshot(seeded)

        with _fail_first(seeded, "DELETE FROM", LOCK_CONFLICTS["mariadb deadlock"]):
            with pytest.raises(OperationalError):
                seeded.save_config(_without_service(conf, "gone.test"), "api", changed=True)

        assert _count(seeded, Services, id="gone.test") == 1


class TestPartialSaveTakesTheLock:
    def test_the_write_lock_is_the_first_statement_of_a_partial_save(self, seeded):
        statements = []

        def record(conn, cursor, statement, parameters, context, executemany):
            statements.append(statement.upper())

        event.listen(seeded.sql_engine, "before_cursor_execute", record)
        try:
            assert isinstance(_patch_global(seeded, "patched"), set)
        finally:
            event.remove(seeded.sql_engine, "before_cursor_execute", record)

        assert "BW_METADATA" in statements[0], statements[:3]

    @pytest.mark.parametrize("name", list(LOCK_CONFLICTS))
    def test_a_lock_conflict_at_the_lock_is_a_retryable_refusal(self, seeded, monkeypatch, name):
        def busy(session_):
            raise _operational_error(LOCK_CONFLICTS[name])

        monkeypatch.setattr(seeded, "_lock_config_writes", busy)
        ret = _patch_global(seeded, "patched")

        assert isinstance(ret, str) and RETRYABLE in ret and "Try again" in ret, ret
        assert _global_value(seeded) is None
        assert seeded.readonly is False

    def test_a_partial_save_does_not_need_a_token(self, seeded):
        """It writes only the keys it posts: a change committed since it started is not a reason to refuse it."""
        _create(seeded, "base.test")
        assert isinstance(_patch_global(seeded, "one"), set)
        assert isinstance(_patch_global(seeded, "two"), set)
        assert _global_value(seeded) == "two"


class TestDeadlockWithACustomConfigSave:
    """A tokened save that deletes a service takes ``bw_metadata`` and then the service's rows; ``save_custom_configs`` takes
    the rows and then ``bw_metadata``. On PostgreSQL, MariaDB and MySQL that is a deadlock, and the engine aborts one side.

    SQLite cannot reach it: the lock statement of the tokened save takes the database-wide write lock, so the other
    writer waits for it whole. The test still runs there and asserts what does happen.
    """

    def test_the_tokened_delete_is_refused_or_applied_never_raised_and_the_other_writer_is_kept(self, seeded, quiet_logger, fallback_available):
        from Database import Database

        _create(seeded, "base.test")
        _create(seeded, "svc.test")
        before = _rows_of(seeded, "svc.test")
        token_a, conf_a = _snapshot(seeded)
        conf_a = _without_service(conf_a, "svc.test")
        other = Database(quiet_logger, sqlalchemy_string=seeded.database_uri, log=False)
        payload = [{"service_id": "svc.test", "type": "http", "name": "cc-svc.test", "data": "# written by b", "method": "api"}]

        a_paused, release_a, b_done = threading.Event(), threading.Event(), threading.Event()
        results, errors = {}, {}
        compare = seeded._config_token_of

        def compare_then_pause(session_):  # A holds the write lock and has compared: its deletes come after the pause
            current = compare(session_)
            a_paused.set()
            if not release_a.wait(WAIT):
                raise AssertionError("A was never released")
            return current

        seeded._config_token_of = compare_then_pause

        def run(name, call):
            try:
                results[name] = call()
            except BaseException as e:  # reported by the test, a dead thread must not hang it
                errors[name] = e
            finally:
                if name == "B":
                    b_done.set()

        thread_a = threading.Thread(target=run, args=("A", lambda: _save(seeded, conf_a, token_a)), daemon=True)
        thread_b = threading.Thread(target=run, args=("B", lambda: other.save_custom_configs(payload, "api", changed=True)), daemon=True)
        try:
            thread_a.start()
            _wait_for(a_paused, "A to pass its compare", thread_a)
            thread_b.start()
            b_blocked = not b_done.wait(BLOCKED_GRACE)  # B writes its rows, then waits for the lock A holds
        finally:
            release_a.set()
            thread_a.join(WAIT)
            thread_b.join(WAIT)
            seeded._config_token_of = compare
            other.close()

        assert not thread_a.is_alive() and not thread_b.is_alive(), "a save never finished"
        assert b_blocked, "B did not wait for the lock A holds"
        assert not errors, errors
        assert seeded.readonly is False
        assert fallback_available == []
        a = results["A"]
        assert isinstance(a, set) or (isinstance(a, str) and RETRYABLE in a), a
        if isinstance(a, str):  # refused: nothing of A was written, B's write is there whole
            assert _rows_of(seeded, "svc.test") == before
            with session(seeded) as s:
                assert bytes(s.scalars(select(Custom_configs).filter_by(service_id="svc.test", name="cc-svc.test")).one().data) == b"# written by b"
        else:  # applied: the service is gone with its settings and job cache (SQLite: B then writes its row, as any save after the delete would)
            assert {key: count for key, count in _rows_of(seeded, "svc.test").items() if key != "custom_configs"} == {
                "service": 0,
                "settings": 0,
                "job_cache": 0,
            }
            assert _count(seeded, Services, id="base.test") == 1


ROUTER_SCRIPT = r"""
import json, logging, sys, types
repo, uri, mode = sys.argv[1], sys.argv[2], sys.argv[3]
for path in ("src/api", "src/common/db", "src/common/utils", "src/common/api", "src/common/gen"):
    sys.path.insert(0, f"{repo}/{path}")
guard = types.ModuleType("app.auth.guard")
guard.guard = lambda: None
sys.modules["app.auth.guard"] = guard
from Database import Database
import app.routers.services as router
from app.schemas import ServiceCreateRequest, ServiceUpdateRequest

logger = logging.getLogger("router")
logger.addHandler(logging.NullHandler())
db = Database(logger, sqlalchemy_string=uri, log=False)
router.get_db = lambda: db


def create_late(name):
    token = db.get_config_token()
    conf = db.get_non_default_settings(methods=False, with_drafts=True)
    conf[f"{name}_IS_DRAFT"] = "no"
    conf[f"{name}_SERVER_NAME"] = name
    conf[f"{name}_ALPHA_MS"] = "late"
    conf["SERVER_NAME"] = " ".join(sorted(set(conf["SERVER_NAME"].split()) | {name}))
    ret = db.save_config(conf, "api", changed=True, config_token=token)
    assert isinstance(ret, set), ret


calls = {"n": 0}
original = db.is_valid_setting


def overlapping_validation(*args, **kwargs):
    # the window of the finding: a PATCH validates its variables between its snapshot and its save
    if mode == "always" or calls["n"] == 0:
        calls["n"] += 1
        create_late(f"late{calls['n']}.test")
    return original(*args, **kwargs)


if mode == "deadlock":
    # the engine aborts the first write of the save as a deadlock victim, once: the retry of the router must apply the PATCH
    from sqlalchemy import event
    from sqlalchemy.exc import OperationalError

    class Deadlock(Exception):
        pass

    failed = []

    def deadlock_once(conn, cursor, statement, parameters, context, executemany):
        if not failed and statement.upper().startswith(("UPDATE BW_SERVICES_SETTINGS", "INSERT INTO BW_SERVICES_SETTINGS")):
            failed.append(statement)
            raise OperationalError(statement, {}, Deadlock(1213, "Deadlock found when trying to get lock; try restarting transaction"))

    event.listen(db.sql_engine, "before_cursor_execute", deadlock_once)
else:
    db.is_valid_setting = overlapping_validation
resp = router.update_service("base.test", ServiceUpdateRequest(variables={"ALPHA_MS": "patched"}))
services = sorted(db.get_non_default_settings(methods=False, with_drafts=True)["SERVER_NAME"].split())
print(json.dumps({"status": resp.status_code, "body": json.loads(resp.body), "services": services, "attempts": calls["n"], "readonly": db.readonly, "deadlocks": len(failed) if mode == "deadlock" else 0}))
"""


class TestApiRouterOverlap:
    """``PATCH /services/{service}`` overlapped by a create, through the real router function."""

    def _patch_while_another_save_creates(self, seeded, mode):
        _create(seeded, "base.test")
        run = subprocess.run(
            [sys.executable, "-I", "-c", ROUTER_SCRIPT, str(REPO), seeded.database_uri, mode],
            capture_output=True,
            text=True,
            timeout=120,
        )
        assert run.returncode == 0, run.stderr
        return json.loads(run.stdout.strip().splitlines()[-1])

    def test_an_overlapped_patch_keeps_the_created_service_and_is_applied(self, seeded):
        result = self._patch_while_another_save_creates(seeded, "once")
        assert result["status"] == 200, result
        assert "late1.test" in result["services"], result
        assert _alpha_ms(seeded, "base.test") == "patched"
        assert _rows_of(seeded, "late1.test")["service"] == 1

    def test_a_patch_that_keeps_losing_the_race_answers_409_and_loses_nothing(self, seeded):
        result = self._patch_while_another_save_creates(seeded, "always")
        assert result["status"] == 409, result
        assert STALE in result["body"]["message"]
        assert result["attempts"] == 3
        assert {"late1.test", "late2.test", "late3.test"} <= set(result["services"]), result
        assert _alpha_ms(seeded, "base.test") == "keepalive"

    def test_a_patch_hit_by_a_deadlock_is_retried_and_applied(self, seeded):
        """The engine aborts the save after the lock: the caller of the router sees the retry succeed, not a 500."""
        result = self._patch_while_another_save_creates(seeded, "deadlock")
        assert result["status"] == 200, result
        assert result["deadlocks"] == 1
        assert result["readonly"] is False
        assert _alpha_ms(seeded, "base.test") == "patched"

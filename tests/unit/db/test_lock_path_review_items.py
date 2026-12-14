"""Five review items of the database lock path (wave 28, FIX-LOCK-6), one test group each.

1. ``_db_session`` classifies a refused lock before it looks for a read-only marker in the error text.
2. The flag block that ends ``save_config`` tolerates a missing table or column (in a savepoint) and nothing else.
3. A refused lock while the resource groups are validated reaches the refusal boundary, not the caller as driver text.
4. The refusal log never prints a driver message or an SQL literal (``test_lock_refusal_log.py`` pins the line itself).
5. A failed enrollment attempt that cannot be recorded is retried in a fresh transaction, and logged when it never lands.
   FIX-ENROLL-1020: a correct code whose redemption met a MariaDB snapshot restart (1020) is redeemed on a rerun.

FIX-LOCK-7 adds: the enrollment attempt limit holds under contention and when a write is lost (5), and a savepoint cleanup never
replaces the error that ended it (6).

The driver errors are injected as in ``test_lock_refusal_boundary.py``; SQLite cannot raise them.
"""

import re
from unittest.mock import MagicMock

import pytest
from db_methods.common import lock_refused, savepoint_scope, tolerate_old_schema  # type: ignore
from db_methods import instances as instances_module  # type: ignore
from db_methods.instances import ENROLLMENT_MAX_FAILURES, ENROLLMENT_REJECTED  # type: ignore
from db_methods.locations import _LOCATION_LOCK_ERROR  # type: ignore
from fixtures.seed import add_setting, session
from model import Instances  # type: ignore
from sqlalchemy import event, text
from sqlalchemy.exc import OperationalError, ProgrammingError
from test_lock_refusal_boundary import CODES, SERVICE, _Driver, _raise_at, _save_config, _world, render_for_update_on_sqlite  # noqa: F401
from test_suppressed_lock_refusal import _initialized, _inject

FLAG_ROWS = re.compile(r"^UPDATE bw_plugins")
GROUPS = re.compile(r"^SELECT bw_resource_groups")


# --- 1. read-only marker in a refused lock -------------------------------------------------------------------------------


def _lock_error(text: str) -> OperationalError:
    return OperationalError("UPDATE bw_services SET name = %s", (text,), _Driver(1213, f"Deadlock found ({text})"))


@pytest.mark.parametrize("marker", ["Access denied", "read-only", "readonly", "command denied"])
@pytest.mark.parametrize("fallback_uri", [None, "sqlite:///other.db"], ids=["no-replica", "replica"])
def test_a_refused_lock_whose_text_holds_a_read_only_marker_does_not_flip_the_instance(db, monkeypatch, marker, fallback_uri):
    calls = []
    monkeypatch.setattr(db, "retry_connection", lambda *args, **kwargs: calls.append(kwargs))
    monkeypatch.setattr(db, "readonly", False)
    monkeypatch.setattr(db, "database_uri_readonly", fallback_uri)

    with pytest.raises(OperationalError):
        with db._db_session():
            raise _lock_error(marker)

    assert calls == []
    assert db.readonly is False


def test_a_real_read_only_error_still_flips_the_instance(db, monkeypatch):
    calls = []
    monkeypatch.setattr(db, "retry_connection", lambda *args, **kwargs: calls.append(kwargs))
    monkeypatch.setattr(db, "readonly", False)

    with pytest.raises(OperationalError):
        with db._db_session():
            raise OperationalError("UPDATE bw_services SET x = 1", (), _Driver(1290, "The MariaDB server is running with the --read-only option"))

    assert calls and db.readonly is True


# --- 2. the flag block of save_config ------------------------------------------------------------------------------------


def _saved_mode(db) -> str:
    return db.get_non_default_settings().get(f"{SERVICE}_SECURITY_MODE", "block")


@pytest.mark.parametrize(
    "orig",
    [
        _Driver('relation "bw_plugins" does not exist', sqlstate="42P01"),
        _Driver(1054, "Unknown column 'last_config_change' in 'field list'"),
        _Driver("no such table: bw_plugins", sqlite_errorcode=1),
    ],
    ids=["pg-42P01", "mariadb-1054", "sqlite-table"],
)
def test_the_flag_block_tolerates_a_missing_table_or_column(db, monkeypatch, request, orig):
    _world(db, monkeypatch)
    call = _save_config(db)

    fired = _inject(db, request, FLAG_ROWS, lambda: orig)
    result = call()

    assert fired, "the flag block never ran"
    assert not isinstance(result, str), result
    assert _saved_mode(db) == "detect"


@pytest.mark.parametrize(
    "orig",
    [
        _Driver("syntax error at or near", sqlstate="42601"),
        _Driver("permission denied for table bw_plugins", sqlstate="42501"),
        _Driver(2013, "Lost connection to MySQL server during query"),
    ],
    ids=["syntax", "permission", "lost-connection"],
)
@pytest.mark.parametrize("error_class", [ProgrammingError, OperationalError])
def test_the_flag_block_lets_every_other_error_out(db, monkeypatch, request, orig, error_class):
    _world(db, monkeypatch)
    call = _save_config(db)

    def inject():
        # ``_inject`` raises OperationalError; this one raises the class asked for.
        from sqlalchemy import event

        fired = []

        def listener(_connection, _cursor, statement, parameters, _context, _executemany):
            flat = " ".join(statement.split())
            if not fired and FLAG_ROWS.search(flat):
                fired.append(flat)
                raise error_class(flat, parameters, orig)

        event.listen(db.sql_engine, "before_cursor_execute", listener)
        request.addfinalizer(lambda: event.remove(db.sql_engine, "before_cursor_execute", listener))
        return fired

    fired = inject()
    try:
        result = call()
    except (ProgrammingError, OperationalError):
        result = None

    assert fired, "the flag block never ran"
    # Reported as success (a set of changed plugins) before: the flag write was swallowed and the save went through.
    assert result is None or isinstance(result, str), result
    assert _saved_mode(db) == "block", "the save committed although its flag write failed"


# --- 3. lock refusal while the resource groups are validated -------------------------------------------------------------


def _group_save(db):
    add_setting(db, "WHITELIST_IP", context="multisite")
    config = {"MULTISITE": "yes", "SERVER_NAME": SERVICE, f"{SERVICE}_USE_REVERSE_PROXY": "yes"}
    assert not isinstance(db.save_config(config, "api", changed=True), str)
    return lambda: db.save_config({**config, f"{SERVICE}_WHITELIST_IP": "@trusted"}, "api", changed=True)


@pytest.mark.parametrize("code", ["mariadb-1020", "mysql-1213", "postgresql-40P01", "postgresql-55P03"])
def test_a_refusal_while_the_groups_are_validated_is_the_retryable_answer(db, monkeypatch, request, code):
    _world(db, monkeypatch)
    call = _group_save(db)

    fired = _raise_at(db, request, GROUPS, code, times=3)
    result = call()

    assert fired, "the resource groups were never read"
    assert result == _LOCATION_LOCK_ERROR, result


def test_a_snapshot_restart_while_the_groups_are_validated_is_retried(db, monkeypatch, request):
    _world(db, monkeypatch)
    call = _group_save(db)

    fired = _raise_at(db, request, GROUPS, "mariadb-1020", times=1)
    result = call()

    assert len(fired) == 1
    # The retry reads the groups again and answers the unknown group, not a refusal.
    assert result != _LOCATION_LOCK_ERROR
    assert "Could not lock" not in str(result) and "1020" not in str(result)


def test_another_error_while_the_groups_are_validated_is_still_the_driver_text(db, monkeypatch, request):
    _world(db, monkeypatch)
    call = _group_save(db)

    from sqlalchemy import event

    def listener(_connection, _cursor, statement, parameters, _context, _executemany):
        if GROUPS.search(" ".join(statement.split())):
            raise OperationalError(statement, parameters, _Driver(2013, "Lost connection"))

    event.listen(db.sql_engine, "before_cursor_execute", listener)
    request.addfinalizer(lambda: event.remove(db.sql_engine, "before_cursor_execute", listener))

    result = call()

    assert isinstance(result, str) and result != _LOCATION_LOCK_ERROR


# --- 5. an enrollment failure that cannot be recorded --------------------------------------------------------------------

UPDATE_INSTANCES = re.compile(r"^UPDATE bw_instances")


@pytest.fixture
def enrolling(db, monkeypatch):
    monkeypatch.setattr("db_methods.instances.sleep", lambda _seconds: None)
    monkeypatch.setattr(instances_module, "_UNRECORDED_ENROLLMENT_FAILURES", {})
    _initialized(db, monkeypatch, keyring=True)
    assert db.add_instance("bw-1", 5000, "bwapi", "ui") == ""
    code, error = db.issue_enrollment_code("bw-1")
    assert error == ""
    return db, code


def _failures(db) -> int:
    with session(db) as s:
        return s.query(Instances).filter_by(hostname="bw-1").one().enroll_failures


@pytest.mark.parametrize("code", ["mariadb-1020", "mysql-1213", "postgresql-40P01"])
def test_a_refused_failure_write_is_retried_in_a_fresh_transaction(enrolling, request, code):
    db, _code = enrolling

    fired = _raise_at(db, request, UPDATE_INSTANCES, code, times=2)
    assert db.redeem_enrollment_code("bw-1", "wrong") == (None, ENROLLMENT_REJECTED)

    assert len(fired) == 2
    assert _failures(db) == 1, "the failed attempt was not counted"


def test_the_burn_is_not_lost_under_contention(enrolling, request):
    db, right = enrolling
    for _ in range(ENROLLMENT_MAX_FAILURES - 1):
        assert db.redeem_enrollment_code("bw-1", "wrong") == (None, ENROLLMENT_REJECTED)

    fired = _raise_at(db, request, UPDATE_INSTANCES, "mysql-1213", times=1)
    assert db.redeem_enrollment_code("bw-1", "wrong") == (None, ENROLLMENT_REJECTED)

    assert fired
    assert db.get_instance("bw-1")["enrollment_state"] == "none", "the code survived its last allowed failure"
    assert db.redeem_enrollment_code("bw-1", right) == (None, ENROLLMENT_REJECTED)


def test_a_failure_that_never_lands_is_logged_and_still_refused(enrolling, monkeypatch, request):
    db, right = enrolling
    logger = MagicMock()
    monkeypatch.setattr(db, "logger", logger)

    fired = _raise_at(db, request, UPDATE_INSTANCES, "mysql-1213", times=3)
    assert db.redeem_enrollment_code("bw-1", "wrong") == (None, ENROLLMENT_REJECTED)

    assert len(fired) == 3
    assert any("Could not record a failed enrollment attempt" in str(call) for call in logger.error.call_args_list)
    # Nothing was consumed: the right code still works once the contention is over.
    assert db.redeem_enrollment_code("bw-1", right)[1] == ""


def _set_failures(db, value: int) -> None:
    with session(db) as s:
        s.query(Instances).filter_by(hostname="bw-1").one().enroll_failures = value


def test_parallel_guesses_burn_the_code_at_the_limit_whatever_the_earlier_read_said(enrolling, monkeypatch):
    """The burn used to be decided on the count read before the write: a guess that read 3 while another one landed 4 wrote 5 and burned nothing."""
    db, right = enrolling
    _set_failures(db, ENROLLMENT_MAX_FAILURES - 2)
    real_compare = instances_module.compare_digest
    raced = []

    def compare_after_a_parallel_guess(*args):
        if not raced:
            raced.append(True)
            _set_failures(db, ENROLLMENT_MAX_FAILURES - 1)  # the other guess landed after our read
        return real_compare(*args)

    monkeypatch.setattr(instances_module, "compare_digest", compare_after_a_parallel_guess)

    assert db.redeem_enrollment_code("bw-1", "wrong") == (None, ENROLLMENT_REJECTED)

    assert raced
    assert _failures(db) == ENROLLMENT_MAX_FAILURES
    assert db.get_instance("bw-1")["enrollment_state"] == "none", "the guess that crossed the limit left the code alive"
    assert db.redeem_enrollment_code("bw-1", right) == (None, ENROLLMENT_REJECTED)


def test_guesses_whose_writes_are_all_refused_still_count_against_the_limit(enrolling, request):
    """Three refused writes used to leave the guess uncounted, so contention bought unlimited guesses."""
    db, right = enrolling
    fired = _raise_at(db, request, UPDATE_INSTANCES, "mysql-1213", times=3 * ENROLLMENT_MAX_FAILURES)

    for _ in range(ENROLLMENT_MAX_FAILURES):
        assert db.redeem_enrollment_code("bw-1", "wrong") == (None, ENROLLMENT_REJECTED)

    assert len(fired) == 3 * ENROLLMENT_MAX_FAILURES
    assert _failures(db) == 0, "no write landed, so the database knows nothing of the guesses"
    # The right code is now refused like a wrong one, and the answer is the same opaque message.
    assert db.redeem_enrollment_code("bw-1", right) == (None, ENROLLMENT_REJECTED)
    assert db.get_instance("bw-1")["enrollment_state"] == "none"


def test_recorded_and_unrecorded_guesses_add_up(enrolling, request):
    db, right = enrolling
    for _ in range(ENROLLMENT_MAX_FAILURES - 2):
        assert db.redeem_enrollment_code("bw-1", "wrong") == (None, ENROLLMENT_REJECTED)
    _raise_at(db, request, UPDATE_INSTANCES, "mysql-1213", times=6)
    for _ in range(2):
        assert db.redeem_enrollment_code("bw-1", "wrong") == (None, ENROLLMENT_REJECTED)

    assert db.redeem_enrollment_code("bw-1", right) == (None, ENROLLMENT_REJECTED)


def test_a_reissued_code_starts_clean_after_unrecorded_guesses(enrolling, request):
    db, _old = enrolling
    _raise_at(db, request, UPDATE_INSTANCES, "mysql-1213", times=3 * ENROLLMENT_MAX_FAILURES)
    for _ in range(ENROLLMENT_MAX_FAILURES):
        db.redeem_enrollment_code("bw-1", "wrong")

    fresh, error = db.issue_enrollment_code("bw-1")
    assert error == ""
    assert db.redeem_enrollment_code("bw-1", fresh)[1] == ""


# The success UPDATE sets the credential; the failure UPDATE only moves the counter, so this tells them apart.
REDEEM_UPDATE = re.compile(r"^UPDATE bw_instances SET credential_ciphertext")


def _state(db) -> str:
    return db.get_instance("bw-1")["enrollment_state"]


@pytest.mark.parametrize("wrong_guesses", [0, 2])
def test_a_snapshot_restart_at_the_redemption_runs_it_again_and_redeems(enrolling, request, wrong_guesses):
    """MariaDB 1020 on the success UPDATE (a wrong guess committed on the row after it was read) refused a correct code."""
    db, right = enrolling
    for _ in range(wrong_guesses):
        assert db.redeem_enrollment_code("bw-1", "wrong") == (None, ENROLLMENT_REJECTED)

    fired = _raise_at(db, request, REDEEM_UPDATE, "mariadb-1020", times=1)
    credential, error = db.redeem_enrollment_code("bw-1", right)

    assert (len(fired), error) == (1, "")
    assert credential and db.get_instance_credential("bw-1") == credential
    assert _state(db) == "enrolled"
    assert _failures(db) == 0
    # Single use: the code is spent, the same code again is the opaque rejection and mints nothing.
    assert db.redeem_enrollment_code("bw-1", right) == (None, ENROLLMENT_REJECTED)
    assert db.get_instance_credential("bw-1") == credential


def test_three_snapshot_restarts_in_a_row_end_in_the_rejection_and_keep_the_code(enrolling, request):
    db, right = enrolling

    fired = _raise_at(db, request, REDEEM_UPDATE, "mariadb-1020", times=3)
    assert db.redeem_enrollment_code("bw-1", right) == (None, ENROLLMENT_REJECTED)

    assert len(fired) == 3
    assert db.get_instance_credential("bw-1") is None
    assert _state(db) == "pending", "a refused write must not spend the code"
    assert db.redeem_enrollment_code("bw-1", right)[1] == ""


@pytest.mark.parametrize("code", ["mysql-1213", "mysql-1205", "postgresql-40P01", "postgresql-55P03", "sqlite-busy"])
def test_any_other_refused_lock_at_the_redemption_is_not_retried(enrolling, request, code):
    db, right = enrolling

    fired = _raise_at(db, request, REDEEM_UPDATE, code, times=3)
    assert db.redeem_enrollment_code("bw-1", right) == (None, ENROLLMENT_REJECTED)

    assert len(fired) == 1, "only 1020 asks for a restart"
    assert db.get_instance_credential("bw-1") is None


def test_a_non_lock_error_at_the_redemption_is_not_retried(enrolling, request):
    db, right = enrolling
    fired = []

    def listener(_connection, _cursor, statement, parameters, _context, _executemany):
        if REDEEM_UPDATE.search(" ".join(statement.split())):
            fired.append(statement)
            raise ProgrammingError(statement, parameters, _Driver(1064, "syntax"))

    event.listen(db.sql_engine, "before_cursor_execute", listener)
    request.addfinalizer(lambda: event.remove(db.sql_engine, "before_cursor_execute", listener))

    assert db.redeem_enrollment_code("bw-1", right) == (None, ENROLLMENT_REJECTED)
    assert len(fired) == 1


def test_a_rerun_after_someone_else_redeemed_the_code_is_rejected_and_mints_nothing(enrolling, request):
    """The rerun starts from its read: a code another redemption spent in the meantime is a lost race, never a second credential."""
    db, right = enrolling
    fired = []

    def listener(_connection, _cursor, statement, parameters, _context, _executemany):
        if not fired and REDEEM_UPDATE.search(" ".join(statement.split())):
            fired.append(statement)
            with db.sql_engine.begin() as other:  # the winner commits, then the loser is told to restart
                other.execute(
                    text("UPDATE bw_instances SET enroll_token_hash = NULL, enroll_token_expires_at = NULL, enroll_code_state = 'none' WHERE hostname = 'bw-1'")
                )
            raise OperationalError(statement, parameters, CODES["mariadb-1020"]())

    event.listen(db.sql_engine, "before_cursor_execute", listener)
    request.addfinalizer(lambda: event.remove(db.sql_engine, "before_cursor_execute", listener))

    assert db.redeem_enrollment_code("bw-1", right) == (None, ENROLLMENT_REJECTED)

    assert len(fired) == 1
    assert db.get_instance_credential("bw-1") is None


# --- 6. a savepoint cleanup never replaces the error that ended it -------------------------------------------------------

SAVEPOINT_ROLLBACK = re.compile(r"^ROLLBACK TO SAVEPOINT")


def _gone_savepoint(db, request):
    """The engine ended the transaction (a MariaDB deadlock): rolling the savepoint back answers 1305."""
    from sqlalchemy import event

    def listener(_connection, _cursor, statement, parameters, _context, _executemany):
        if SAVEPOINT_ROLLBACK.search(" ".join(statement.split())):
            raise OperationalError(statement, parameters, _Driver(1305, "SAVEPOINT sa_savepoint_1 does not exist"))

    event.listen(db.sql_engine, "before_cursor_execute", listener)
    request.addfinalizer(lambda: event.remove(db.sql_engine, "before_cursor_execute", listener))


def _began(s):
    """A statement first: the session only takes its connection (and so emits SAVEPOINT) once it has something to run."""
    s.execute(text("SELECT 1"))
    return s


def _refused(s) -> OperationalError:
    """A statement inside the savepoint (it is only emitted once the nested transaction has a connection), then the refusal."""
    s.execute(text("SELECT 2"))
    return _deadlock()


def _deadlock() -> OperationalError:
    return OperationalError("SELECT 1", (), _Driver(1213, "Deadlock found when trying to get lock"))


def test_a_savepoint_scope_raises_the_original_error_when_its_rollback_fails(db, request):
    _gone_savepoint(db, request)
    with db._db_session() as s:
        _began(s)
        with pytest.raises(OperationalError) as caught:
            with savepoint_scope(s):
                raise _refused(s)
    assert lock_refused(caught.value), caught.value.orig.args


def test_the_plain_savepoint_context_does_replace_it(db, request):
    """The shape that was fixed, pinned so the helper is not removed as redundant."""
    _gone_savepoint(db, request)
    with db._db_session() as s:
        _began(s)
        with pytest.raises(OperationalError) as caught:
            with s.begin_nested():
                raise _refused(s)
    assert not lock_refused(caught.value), "SQLAlchemy no longer replaces the error: savepoint_scope may be unnecessary"


def test_a_savepoint_scope_still_commits_and_rolls_back(db):
    with db._db_session() as s:
        _began(s)
        with savepoint_scope(s):
            s.execute(text("SELECT 2"))
        with pytest.raises(ValueError):
            with savepoint_scope(s):
                s.execute(text("SELECT 2"))
                raise ValueError("body")


def test_the_tolerance_block_raises_the_original_refusal_not_the_cleanup_error(db, request):
    _gone_savepoint(db, request)
    with db._db_session() as s:
        _began(s)
        with pytest.raises(OperationalError) as caught:
            with tolerate_old_schema(s):
                raise _refused(s)
    assert lock_refused(caught.value)


def test_the_location_validation_classifies_the_original_error(db, request):
    from db_methods.locations import saved_location_conflict  # type: ignore

    _gone_savepoint(db, request)
    with db._db_session() as s:
        _began(s)

        class Pending:
            snapshots = ()

            def get_service_redirects(self):
                raise _refused(s)

        with pytest.raises(OperationalError) as caught:
            saved_location_conflict(db, s, Pending())
    assert lock_refused(caught.value)


@pytest.mark.parametrize("code", ["mysql-1213", "postgresql-40P01", "mariadb-1020"])
def test_a_deadlock_that_also_ends_the_savepoint_is_still_the_retryable_refusal(db, monkeypatch, request, code):
    """The engine rolled the transaction back (1213): the savepoint cleanup answered 1305 and the caller got raw driver text."""
    _world(db, monkeypatch)
    call = _group_save(db)

    fired = _raise_at(db, request, GROUPS, code, times=3)
    _gone_savepoint(db, request)
    result = call()

    assert fired, "the resource groups were never read"
    assert result == _LOCATION_LOCK_ERROR, result


@pytest.mark.parametrize("code", ["mysql-1213", "postgresql-40P01"])
def test_a_refusal_while_a_template_validates_its_groups_is_the_retryable_answer(db, monkeypatch, request, code):
    """The template validation logged the refusal as "could not load resource groups" and went on, with the transaction gone."""
    from test_templates import _resource_template_args, _seed_resource_group_templates

    _seed_resource_group_templates(db)
    fired = _raise_at(db, request, GROUPS, code, times=3)
    _gone_savepoint(db, request)

    result = db.create_template("valid", **_resource_template_args("BLACKLIST_IP", "@office"))

    assert fired, "the resource groups were never read"
    assert result == _LOCATION_LOCK_ERROR, result
    assert "valid" not in db.get_templates()


# --- 7. a savepoint cleanup that fails unexpectedly takes the outer transaction with it ---------------------------------


def _failing_savepoint_rollback(db, request, code=2013, message="Lost connection to MySQL server during query"):
    """The cleanup fails for a reason that is not 'the transaction is gone': the connection dropped."""
    from sqlalchemy import event

    def listener(_connection, _cursor, statement, parameters, _context, _executemany):
        if SAVEPOINT_ROLLBACK.search(" ".join(statement.split())):
            raise OperationalError(statement, parameters, _Driver(code, message))

    event.listen(db.sql_engine, "before_cursor_execute", listener)
    request.addfinalizer(lambda: event.remove(db.sql_engine, "before_cursor_execute", listener))


def _count_calls(monkeypatch, obj, name):
    calls = []
    original = getattr(obj, name)

    def wrapper(*args, **kwargs):
        calls.append(name)
        return original(*args, **kwargs)

    monkeypatch.setattr(obj, name, wrapper)
    return calls


@pytest.mark.parametrize("code, message", [(2013, "Lost connection to MySQL server during query"), (1305, "SAVEPOINT sa_savepoint_1 does not exist")])
def test_a_failed_savepoint_cleanup_rolls_the_outer_transaction_back_and_keeps_the_primary_error(db, request, monkeypatch, code, message):
    _failing_savepoint_rollback(db, request, code, message)
    with db._db_session() as s:
        _began(s)
        rollbacks = _count_calls(monkeypatch, s, "rollback")
        with pytest.raises(OperationalError) as caught:
            with savepoint_scope(s):
                raise _refused(s)
    assert lock_refused(caught.value), "the cleanup error replaced the primary one"
    assert rollbacks, "the outer transaction was left for the caller in an unknown state"


def test_a_savepoint_cleanup_that_works_leaves_the_outer_transaction_alone(db, monkeypatch):
    with db._db_session() as s:
        _began(s)
        rollbacks = _count_calls(monkeypatch, s, "rollback")
        with pytest.raises(ValueError):
            with savepoint_scope(s):
                s.execute(text("SELECT 2"))
                raise ValueError("body")
        assert rollbacks == [], "a healthy cleanup must not discard the writes before the block"


def test_the_session_is_invalidated_when_even_the_outer_rollback_fails(db, request, monkeypatch):
    _failing_savepoint_rollback(db, request)
    with db._db_session() as s:
        _began(s)
        monkeypatch.setattr(s, "rollback", MagicMock(side_effect=OperationalError("ROLLBACK", (), _Driver(2013, "gone"))))
        invalidated = _count_calls(monkeypatch, s.registry(), "invalidate")
        with pytest.raises(OperationalError) as caught:
            with savepoint_scope(s):
                raise _refused(s)
    assert lock_refused(caught.value)
    assert invalidated == ["invalidate"]


def test_the_tolerance_block_does_not_carry_on_when_the_cleanup_of_an_old_schema_error_fails(db, request, monkeypatch):
    """An old-schema error is tolerated and the writer goes on: not on a transaction whose savepoint could not be rolled back."""
    _failing_savepoint_rollback(db, request)
    old_schema = ProgrammingError("SELECT 1", (), _Driver(1146, "Table 'bw.bw_missing' doesn't exist"))
    with db._db_session() as s:
        _began(s)
        rollbacks = _count_calls(monkeypatch, s, "rollback")
        with pytest.raises(OperationalError) as caught:
            with tolerate_old_schema(s):
                s.execute(text("SELECT 2"))
                raise old_schema
    assert caught.value.orig.args[0] == 2013, "the failure to clean up is what comes out, not the error that would be swallowed"
    assert rollbacks


def test_the_tolerance_block_still_swallows_an_old_schema_error_whose_cleanup_works(db, monkeypatch):
    with db._db_session() as s:
        _began(s)
        rollbacks = _count_calls(monkeypatch, s, "rollback")
        with tolerate_old_schema(s):
            s.execute(text("SELECT 2"))
            raise ProgrammingError("SELECT 1", (), _Driver(1146, "Table 'bw.bw_missing' doesn't exist"))
        assert rollbacks == []

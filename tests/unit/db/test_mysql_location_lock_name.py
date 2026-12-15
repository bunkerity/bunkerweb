"""The MySQL/MariaDB location lock key is hashed in Python, never by a server function.

MySQL 9.6+ ships ``MD5()`` and ``SHA1()`` in the optional ``classic_hashing`` component, so ``GET_LOCK(CONCAT(..., MD5(...)))`` answered
``1305 FUNCTION db.MD5 does not exist`` and no configuration could be saved (CI run 49341565350).
"""

import logging
from types import SimpleNamespace

import pytest
from db_methods import locations  # type: ignore
from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.pool import NullPool


class _Result:
    def __init__(self, value):
        self._value = value

    def scalar_one(self):
        return self._value


class _Connection:
    """Answers the way MySQL 9.7 does: any statement naming a classic-hashing function is an error."""

    invalidated = False

    def __init__(self, calls):
        self.calls = calls

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def exec_driver_sql(self, statement, parameters=()):
        self.calls.append((statement, parameters))
        if "MD5(" in statement or "SHA1(" in statement:
            raise OperationalError(statement, parameters, Exception(1305, "FUNCTION db.MD5 does not exist"))
        return _Result(1)

    def rollback(self):
        pass

    def invalidate(self):
        self.invalidated = True


class _Session:
    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def rollback(self):
        pass

    def close(self):
        pass


def _fake_db(database, calls, dialect="mysql"):
    engine = SimpleNamespace(dialect=SimpleNamespace(name=dialect), url=SimpleNamespace(database=database), connect=lambda: _Connection(calls))
    return SimpleNamespace(sql_engine=engine, readonly=False, logger=logging.getLogger("lock-name-test"), _db_session=lambda: _Session())


@pytest.mark.parametrize(
    ("database", "digest"),
    [("db", "d77d5e503ad1439f585ac494268b351b"), ("BW_Test", "a8c2c50df07804935a3263d54356274a")],
)
def test_the_lock_name_is_the_md5_of_the_lowercased_database_name(database, digest):
    """Literals, not ``hashlib`` again: they equal what ``MD5(LOWER(DATABASE()))`` gave before, so old and new processes share a lock."""
    name = locations.mysql_location_lock_name(_fake_db(database, []))
    assert name == f"bunkerweb:locations:{digest}"
    assert len(name) == 52 <= 64


@pytest.mark.parametrize("dialect", ["mysql", "mariadb"])
def test_a_save_takes_and_releases_the_lock_without_a_server_hash_function(dialect, monkeypatch):
    calls = []
    db = _fake_db("db", calls, dialect)
    # Skip the ORM session the real code builds on the pinned connection.
    monkeypatch.setattr(locations, "Session", lambda **_: _Session())
    monkeypatch.setattr(locations, "lock_refusal_boundary", lambda *_: _Session())

    with locations.location_write_session(db) as (session, error):
        assert error == ""
        assert session is not None

    name = "bunkerweb:locations:d77d5e503ad1439f585ac494268b351b"
    assert calls == [("SELECT GET_LOCK(%s, 5)", (name,)), ("SELECT RELEASE_LOCK(%s)", (name,))]
    assert not any(function in statement for statement, _ in calls for function in ("MD5(", "SHA1(", "SHA("))


def test_the_name_matches_what_the_server_hashes_where_it_still_can(db):
    """Compatibility with a process of an older version, which hashed on the server (MariaDB, MySQL < 9.6)."""
    if db.sql_engine.dialect.name not in ("mysql", "mariadb"):
        pytest.skip("the named lock is MySQL's and MariaDB's")
    engine = create_engine(db.sql_engine.url, poolclass=NullPool)
    try:
        with engine.connect() as connection:
            try:
                server = connection.exec_driver_sql("SELECT CONCAT('bunkerweb:locations:', MD5(LOWER(DATABASE())))").scalar_one()
            except OperationalError as error:
                if error.orig.args[:1] != (1305,):
                    raise
                pytest.skip("this server has no MD5() (MySQL 9.6+ without classic_hashing)")
    finally:
        engine.dispose()
    assert locations.mysql_location_lock_name(db) == server

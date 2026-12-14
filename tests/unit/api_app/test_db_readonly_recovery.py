"""After a transient read-only failure the API probes the configured primary again, at most once a minute.

Real ``Database`` on the selected engine; only the retry throttle and the engine factory are steered.

Run with:

    BW_API_APP_LANE=1 .venv-unit/bin/pytest tests/unit/api_app/test_db_readonly_recovery.py
"""

from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from sqlalchemy import text

from test_biscuit_run_limit import VERSION, _KEYPAIR  # noqa: E402,F401  (bootstrap: the guard loads its public key once, at import)

import Database as db_module  # noqa: E402
import app.utils as utils  # noqa: E402


def _read(db):
    with db._db_session() as session:
        session.execute(text("SELECT 1"))


def _write(db):
    with db._db_session() as session:
        session.execute(text("CREATE TABLE write_probe (id INT PRIMARY KEY)"))
        session.execute(text("DROP TABLE write_probe"))
        session.commit()


def test_db_pool_is_reused_and_recreated_only_after_engine_is_lost(monkeypatch):
    first, replacement = SimpleNamespace(sql_engine=object(), readonly=False), SimpleNamespace(sql_engine=object(), readonly=False)
    factory = Mock(side_effect=[first, replacement])
    monkeypatch.setattr(db_module, "Database", factory)
    monkeypatch.setattr(utils, "_DB_INSTANCE", None)

    assert utils.get_db() is first
    assert utils.get_db() is first
    first.sql_engine = None
    assert utils.get_db() is replacement
    assert factory.call_count == 2


@pytest.mark.parametrize("attribute,getter", [("_DB_INSTANCE", utils.get_db), ("_API_DB_INSTANCE", utils.get_api_db)])
def test_cached_db_recovers_writes_after_transient_readonly(db, monkeypatch, attribute, getter):
    monkeypatch.setattr(utils, attribute, db)
    with pytest.raises(RuntimeError, match="read-only"):
        with db._db_session():
            raise RuntimeError("read-only")
    assert getter().readonly
    db.last_connection_retry -= timedelta(minutes=2)
    assert getter() is db
    assert not db.readonly
    _write(db)


def test_failed_primary_probe_preserves_reader_and_throttles_retries(db, monkeypatch):
    from sqlalchemy.exc import OperationalError

    monkeypatch.setattr(utils, "_DB_INSTANCE", db)
    reader = db.sql_engine
    db.readonly = True
    db.last_connection_retry = None
    create = Mock(side_effect=OperationalError("connecting", None, OSError("down")))
    monkeypatch.setattr(db, "_create_engine", create)
    for _ in range(2):
        assert utils.get_db().readonly
        assert db.sql_engine is reader
        _read(db)
    assert create.call_count == 1
    assert datetime.now().astimezone() - db.last_connection_retry < timedelta(minutes=1)
    db.database_uri = ""
    db.last_connection_retry = None
    assert utils.get_db().readonly
    assert create.call_count == 1


def test_readonly_fallback_keeps_serving_until_the_primary_accepts_writes(db, db_engine, tmp_path, monkeypatch):
    if db_engine != "sqlite":
        pytest.skip("Uses two independent SQLite files to distinguish primary and fallback reads")
    monkeypatch.setattr(utils, "_DB_INSTANCE", db)
    primary = db.database_uri
    db.database_uri_readonly = f"sqlite:///{tmp_path / 'reader.db'}"
    db.retry_connection(fallback=True)
    reader = db.sql_engine
    with reader.begin() as conn:
        conn.execute(text("CREATE TABLE fallback_only (id INT)"))
    db.readonly = True
    db.database_uri = f"sqlite:///file:{tmp_path / 'reader.db'}?mode=ro&uri=true"
    db.last_connection_retry = None

    assert utils.get_db().readonly
    assert db.sql_engine is reader
    with db._db_session() as session:
        assert session.execute(text("SELECT count(*) FROM fallback_only")).scalar() == 0
    db.database_uri = primary
    db.last_connection_retry -= timedelta(minutes=2)
    assert not utils.get_db().readonly
    assert db.sql_engine.url.database != reader.url.database
    _write(db)

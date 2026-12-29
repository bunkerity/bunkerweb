"""The version check both scheduler wrappers run before anything else.

A first start stopped while it creates the schema (the installer restarts the scheduler about a second into it) leaves
`bw_metadata` without its row. The next start must finish that setup, and must still refuse any other database that lost it.
"""

import os
import re
import subprocess
import sys
from datetime import datetime, timezone

import pytest
from _t7_helpers import ROOT, source
from db_methods.blobs import BLOB_CHUNK_MARKER, blob_store
from fixtures.seed import make_core_plugin, session
from model import Base, Blob_chunks, Custom_configs, Metadata, Plugins, ResourceGroups, Services
from sqlalchemy import text, update
from sqlalchemy.orm import Session

WRAPPERS = {
    "container": ("src/scheduler/entrypoint.sh", r'^current_version=\$\(python3 -c "\n(.*?)^"\)$'),
    "linux": ("src/linux/scripts/bunkerweb-scheduler.sh", r'version_check\.py" << EOL\n(.*?)^EOL$'),
}
INSTALLED = "1.7.0"


def _check(wrapper, db, tmp_path):
    path, pattern = WRAPPERS[wrapper]
    match = re.search(pattern, source(path), re.M | re.S)
    assert match, f"the version check of {path} no longer matches -- re-read the script before trusting this test"
    program = match.group(1).replace("${installed_version}", INSTALLED).replace("/var/tmp/bunkerweb", str(tmp_path))
    assert "$" not in program
    env = {
        **os.environ,
        "PYTHONPATH": ":".join(str(ROOT / "src" / "common" / part) for part in ("db", "utils", "api")),
        "DATABASE_URI": db.database_uri,
        "DATABASE_RETRY_TIMEOUT": "0",
        # One connection must be enough
        "DATABASE_POOL_SIZE": "1",
        "DATABASE_POOL_MAX_OVERFLOW": "0",
        "DATABASE_POOL_TIMEOUT": "2",
    }
    result = subprocess.run([sys.executable, "-c", program], capture_output=True, text=True, env=env, check=False, timeout=60)
    error = tmp_path / "database_error"
    return result.stdout.splitlines()[-1], error.read_text(encoding="utf-8") if error.exists() else ""


@pytest.mark.parametrize("wrapper", WRAPPERS)
def test_the_stored_version_is_read(wrapper, db, tmp_path):
    with db.sql_engine.begin() as conn:
        conn.execute(Metadata.__table__.insert().values(id=1, is_initialized=True, first_config_saved=True, version="1.6.20"))
    assert _check(wrapper, db, tmp_path) == ("1.6.20", "")


@pytest.mark.parametrize("wrapper", WRAPPERS)
@pytest.mark.parametrize(
    "tables", [None, [Metadata.__table__], [Plugins.__table__], []], ids=["all-tables", "metadata-table", "no-metadata-table", "empty-database"]
)
def test_a_first_start_stopped_before_the_version_was_written_is_finished(wrapper, tables, db, tmp_path):
    if tables is not None:
        with db.sql_engine.begin() as conn:
            Base.metadata.drop_all(conn)
            Base.metadata.create_all(conn, tables=tables)
    assert _check(wrapper, db, tmp_path) == (INSTALLED, "")


@pytest.mark.parametrize("wrapper", WRAPPERS)
def test_a_first_start_stopped_after_the_tables_were_filled_is_finished(wrapper, db, tmp_path):
    assert db.init_tables([{}, [make_core_plugin("alpha", settings={})], [], []]) == (True, "")
    with session(db) as s:
        assert s.query(Plugins).count() == 2
        _chunked_plugin(s)
    assert _check(wrapper, db, tmp_path) == (INSTALLED, "")


def _chunked_plugin(s):
    """Data that starts with the marker is stored in chunks on every engine, like a big archive on MySQL."""
    plugin = s.get(Plugins, "alpha") or Plugins(id="alpha", name="alpha", description="", version="1.0", method="manual")
    s.add(plugin)
    plugin.data = blob_store(s, "bw_plugins:alpha", BLOB_CHUNK_MARKER + b"archive")
    s.flush()
    assert s.query(Blob_chunks).count() == 1


def _changed_plugin_data(value):
    def damage(conn):
        with Session(conn) as s:
            _chunked_plugin(s)
            s.execute(update(Plugins).values(data=value))
            s.flush()

    return damage


NOW = datetime.now(timezone.utc)
DATED = {"creation_date": NOW, "last_update": NOW}
LOST_VERSION = {
    "service": lambda conn: conn.execute(Services.__table__.insert().values(id="www.example.com", method="scheduler", is_draft=False, **DATED)),
    "custom-config": lambda conn: conn.execute(Custom_configs.__table__.insert().values(type="http", name="mine", data=b"#", checksum="0", method="manual")),
    "resource-group-of-the-ui": lambda conn: conn.execute(ResourceGroups.__table__.insert().values(id="mine", name="mine", method="ui", **DATED)),
    "custom-config-without-the-metadata-table": lambda conn: [LOST_VERSION["custom-config"](conn), Metadata.__table__.drop(conn)],
    "chunk-of-a-job-cache": lambda conn: conn.execute(Blob_chunks.__table__.insert().values(owner="bw_jobs_cache:1", checksum="0", idx=0, data=b"#")),
    "chunk-of-a-lost-plugin": lambda conn: conn.execute(Blob_chunks.__table__.insert().values(owner="bw_plugins:x", checksum="0", idx=0, data=b"#")),
    "chunk-of-a-plugin-with-inline-data": _changed_plugin_data(b"inline"),
    "chunk-of-another-version-of-the-plugin": _changed_plugin_data(BLOB_CHUNK_MARKER + b"0" * 64),
    "migrated": lambda conn: conn.execute(text("CREATE TABLE alembic_version (version_num VARCHAR(32) NOT NULL)")),
    "older-schema": lambda conn: conn.execute(text("ALTER TABLE bw_plugin_pages DROP COLUMN checksum")),
    "table-this-version-does-not-know": lambda conn: [conn.execute(text(q)) for q in ("CREATE TABLE bw_old (id INTEGER)", "INSERT INTO bw_old VALUES (1)")],
}


@pytest.mark.parametrize("wrapper", WRAPPERS)
@pytest.mark.parametrize("damage", LOST_VERSION.values(), ids=LOST_VERSION)
def test_a_database_that_lost_its_version_is_refused(wrapper, damage, db, tmp_path):
    try:
        with db.sql_engine.begin() as conn:
            damage(conn)
        version, error = _check(wrapper, db, tmp_path)
    finally:
        # A shared server keeps the tables the model does not know: the next test would find them
        with db.sql_engine.begin() as conn:
            for table in ("alembic_version", "bw_old"):
                conn.execute(text(f"DROP TABLE IF EXISTS {table}"))
    assert version == "none" and "restore a database backup" in error

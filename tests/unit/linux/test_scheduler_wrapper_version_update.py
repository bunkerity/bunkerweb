"""The version update both scheduler wrappers run once the database is migrated (or has nothing to migrate).

Each test lifts the shipped update block out of the real wrapper, runs it in bash against a real SQLite `Database`
that holds a `bw_metadata` row, then reads the file back through a second connection. The block must store the
version it was given, whatever it contains, commit it, and stop the wrapper before the scheduler starts when it fails.
"""

import os
import re
import sqlite3
import sys
import textwrap

import pytest
from _t7_helpers import ROOT, bash, source
from model import Metadata

pytestmark = pytest.mark.sqlite

WRAPPERS = {
    # Both wrappers record the version in the branch taken when the stored version is "dev" or "testing".
    "container": ("src/scheduler/entrypoint.sh", r"^\telse\n(?:(?!^\telse\n).)*?UPDATE bw_metadata.*?^\tfi\n"),
    "linux": ("src/linux/scripts/bunkerweb-scheduler.sh", r"^        else\n(?:(?!^        else\n).)*?UPDATE bw_metadata.*?^        fi\n"),
}

PYTHONPATH = ":".join(str(ROOT / "src" / "common" / part) for part in ("db", "utils", "api"))

HARNESS = textwrap.dedent("""\
    log() {{ echo "$*" >&2; }}
    run_as_nginx() {{ "$@"; }}
    python3() {{ "$PY" "$@"; }}
    PYTHON_BIN="$PY"
    bw_tmp_dir=$(mktemp -d)
    installed_version="$INSTALLED_VERSION"
    if false; then :
    {block}
    echo "REACHED SCHEDULER"
    """)


def _program(wrapper):
    path, pattern = WRAPPERS[wrapper]
    match = re.search(pattern, source(path), re.M | re.S)
    assert match, f"the version update block of {path} no longer matches -- re-read the script before trusting this test"
    return HARNESS.format(block=match.group(0))


@pytest.fixture
def metadata_db(db):
    assert db.database_uri.startswith("sqlite"), "this test only runs on SQLite"
    with db.sql_engine.begin() as conn:
        conn.execute(Metadata.__table__.insert().values(id=1, is_initialized=True, first_config_saved=True, version="1.6.19~rc2"))
    return db


def _stored_version(db):
    # A new connection: it only sees what the wrapper committed.
    with sqlite3.connect(db.database_uri.removeprefix("sqlite:///")) as conn:
        return conn.execute("SELECT version FROM bw_metadata WHERE id = 1").fetchone()[0]


def _run(wrapper, db, version, **env):
    environment = {
        **os.environ,
        "PY": sys.executable,
        "PYTHONPATH": PYTHONPATH,
        "DATABASE_URI": db.database_uri,
        "DATABASE_RETRY_TIMEOUT": "0",
        "INSTALLED_VERSION": version,
        **env,
    }
    return bash(_program(wrapper), env=environment, timeout=60)


@pytest.mark.parametrize("wrapper", WRAPPERS)
@pytest.mark.parametrize("version", ["1.6.19~rc3", "1.6.19", "1.6.19-rc3", "1.6.19'; DROP TABLE bw_metadata; --", '1.6.19"x', "a $(true) `b` \\c"])
def test_the_installed_version_is_stored_and_committed(wrapper, version, metadata_db):
    result = _run(wrapper, metadata_db, version)
    assert result.returncode == 0, result.stderr
    assert "REACHED SCHEDULER" in result.stdout
    assert _stored_version(metadata_db) == version
    # The stamp runs no migration: the operator is told so, with the version the database was marked as.
    warnings = [line for line in result.stderr.splitlines() if "⚠️" in line]
    assert len(warnings) == 1, result.stderr
    assert "WARNING" in warnings[0] and "without running a migration" in warnings[0] and "not a supported upgrade" in warnings[0], warnings
    assert version in warnings[0]


@pytest.mark.parametrize("wrapper", WRAPPERS)
def test_a_failed_update_stops_the_wrapper_before_the_scheduler(wrapper, metadata_db):
    with metadata_db.sql_engine.begin() as conn:
        conn.exec_driver_sql("DROP TABLE bw_metadata")
    result = _run(wrapper, metadata_db, "1.6.19~rc3")
    assert result.returncode != 0
    assert "REACHED SCHEDULER" not in result.stdout
    assert "❌" in result.stderr, "the wrapper must log the failure before it exits"
    assert "⚠️" not in result.stderr, "nothing was stamped, so nothing is warned about"

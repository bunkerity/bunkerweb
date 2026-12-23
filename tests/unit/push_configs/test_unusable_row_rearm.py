"""A row with an unusable API port does not keep the healthy instances being pushed and reloaded.

`push-configs` leaves the changes pending when a row that is not "down" cannot be dialled, and the scheduler re-arms pending changes every
APPLY_RETRY_INTERVAL. What ends it is that the scheduler writes every row's status before it dispatches, and the API answers 409 to the
ping of such a row. Real here: those scheduler functions, the database and its change flags, and the push flow.
"""

import ast
from contextlib import suppress
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Optional
from unittest.mock import Mock

import pytest
from API import API  # type: ignore
from sqlalchemy import text

from fixtures.seed import seed_minimal
from test_unusable_instance_row import Run

MAIN_PATH = Path(__file__).resolve().parents[3] / "src" / "scheduler" / "main.py"


def _scheduler(db):
    """The scheduler's status refresh and re-arm, from the source, over an API client that answers as the API routes do."""
    wanted = {"refresh_instance_statuses", "apply_rearm_due", "failed_push_holds", "has_pending_changes", "push_fingerprint", "changes_from_metadata"}
    tree = ast.parse(MAIN_PATH.read_text(encoding="utf-8"))
    tree.body = [
        node
        for node in tree.body
        if (isinstance(node, ast.FunctionDef) and node.name in wanted)
        or (isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "PENDING_CHANGE_FLAGS" for t in node.targets))
    ]

    def ping(hostname):
        # GET /instances/{hostname}/ping: 409 through `get_api_for_hostname` when the row cannot be dialled.
        return API.try_from_instance(db.get_instance(hostname), logger=Mock()) is not None

    client = SimpleNamespace(get_instances=db.get_instances, ping_instance=ping, update_instance=db.update_instance)
    scope = {"API_CLIENT": client, "LOGGER": Mock(), "APPLY_RETRY_INTERVAL": 300, "FAILED_PUSH_FINGERPRINT": None, "datetime": datetime, "Optional": Optional}
    exec(compile(tree, str(MAIN_PATH), "exec"), scope)  # noqa: S102
    return SimpleNamespace(**{name: scope[name] for name in wanted})


def _intervals(tmp_path, db, scheduler, count, *, refresh=True, start=None):
    """The polling loop over `count` retry intervals: dispatch when the flags are new, or when the re-arm says so."""
    now = start or datetime.now().astimezone()
    last_dispatch, reloads, runs = None, [], []
    for tick in range(count):
        changes = scheduler.changes_from_metadata(db.get_metadata())
        if (tick == 0 and scheduler.has_pending_changes(changes)) or scheduler.apply_rearm_due(changes, last_dispatch, now):
            if refresh:
                scheduler.refresh_instance_statuses()
            run = Run(tmp_path / f"run-{now.timestamp()}", None, db=db)
            reloads += run.reloaded
            runs.append(run)
            last_dispatch = now
        now += timedelta(seconds=300)
    return reloads, runs


@pytest.fixture
def fleet(db):
    seed_minimal(db)
    with db.sql_engine.begin() as connection:
        connection.execute(text("DELETE FROM bw_instances"))
    for hostname in ("bw-1", "bw-bad"):
        assert db.add_instance(hostname, 5000, "bwapi", "manual") == ""
    # What 1.6.18 stored; SQLite keeps the text in the integer column.
    with db.sql_engine.begin() as connection:
        connection.execute(text("UPDATE bw_instances SET port = '5000x' WHERE hostname = 'bw-bad'"))
    return db


def _pending(db, scheduler):
    return scheduler.has_pending_changes(scheduler.changes_from_metadata(db.get_metadata()))


def test_one_push_then_quiet_and_repairing_the_row_pushes_to_it(tmp_path, fleet):
    if fleet.sql_engine.dialect.name != "sqlite":
        pytest.skip("only SQLite can store the unusable port")
    scheduler = _scheduler(fleet)
    assert _pending(fleet, scheduler)

    reloads, runs = _intervals(tmp_path, fleet, scheduler, 6)

    assert reloads == [["bw-1"]] and len(runs) == 1
    assert sorted(runs[0].received) == ["bw-1"], "the unusable row is never reported as delivered"
    assert runs[0].state("bw-bad") is None
    assert fleet.get_instance("bw-bad")["status"] == "down"
    assert not _pending(fleet, scheduler)

    # PATCH /instances/{hostname}, the call the UI makes too.
    assert fleet.update_instance_fields("bw-bad", port=5000) == ""
    assert _pending(fleet, scheduler)
    reloads, _ = _intervals(tmp_path, fleet, scheduler, 3)
    assert [sorted(hosts) for hosts in reloads] == [["bw-1", "bw-bad"]]
    assert not _pending(fleet, scheduler)


def test_the_environment_reconcile_raises_the_change_too(fleet):
    with suppress(Exception):
        fleet.clear_applied_changes(fleet.get_metadata(), ("instances",))
    assert not fleet.get_metadata()["instances_changed"]
    rows = [{"hostname": name, "env": {"API_HTTP_PORT": 5000, "API_SERVER_NAME": "bwapi"}} for name in ("bw-1", "bw-bad")]
    assert fleet.update_instances(rows, method="manual") == ""
    assert fleet.get_metadata()["instances_changed"]


def test_without_the_status_refresh_the_same_row_would_push_forever(tmp_path, fleet):
    """The control: what the loop depends on."""
    if fleet.sql_engine.dialect.name != "sqlite":
        pytest.skip("only SQLite can store the unusable port")
    reloads, _ = _intervals(tmp_path, fleet, _scheduler(fleet), 4, refresh=False)
    assert reloads == [["bw-1"]] * 4

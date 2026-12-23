"""One instance row whose API port nothing can be reached on never stops the scheduler's instance rounds.

Dev's `332de6616` made `SCHEDULER.db.get_instances()` loops skip a row that `API.from_instance` raises on (a stored
`5000x` or `70000`) and mark it down. On 1.7 the scheduler holds no `API` clients: every round asks the control plane
about one hostname at a time (`ping_instance`, `get_instance_health`) and writes the status back, so an unusable row
can only fail its own call. These tests pin that: the row is marked down, named in the log, and the instances on both
sides of it are served; the main loop is not reached by the exception.
"""

import pytest

# The module-import sandbox and the module fixtures live in the healthcheck test; reuse them, not a copy.
from test_healthcheck_loading import NO_PENDING_CHANGES, FakeScheduler, scheduler_import, scheduler_main  # noqa: F401

ROWS = [
    {"hostname": "bw-first", "status": "up", "port": 5000},
    {"hostname": "bw-bad", "status": "up", "port": 70000},
    {"hostname": "bw-text", "status": "up", "port": "5000x"},
    {"hostname": "bw-last", "status": "up", "port": 5000},
]
UNUSABLE = {"bw-bad", "bw-text"}


class FleetClient:
    """The API answers for a row it cannot build a client for like an unreachable instance: no answer."""

    readonly = False

    def __init__(self):
        self.status_updates = []

    def get_instances(self):
        return ROWS

    def ping_instance(self, hostname):
        return hostname not in UNUSABLE

    def get_instance_health(self, hostname):
        return (None if hostname in UNUSABLE else "ok"), None

    def update_instance(self, hostname, status):
        self.status_updates.append((hostname, status))
        return ""

    def get_metadata(self):
        return NO_PENDING_CHANGES


@pytest.fixture
def fleet(scheduler_main, monkeypatch):  # noqa: F811
    client = FleetClient()
    monkeypatch.setattr(scheduler_main, "API_CLIENT", client)
    monkeypatch.setattr(scheduler_main, "SCHEDULER", FakeScheduler())
    scheduler_main.APPLYING_CHANGES.clear()
    scheduler_main.HEALTHCHECK_EVENT.clear()
    scheduler_main.LOADING_INSTANCES.clear()
    monkeypatch.setattr(scheduler_main, "LAST_PUSH_DISPATCH", None)
    return client


def test_the_status_refresh_marks_the_bad_rows_down_and_serves_the_others(scheduler_main, fleet):  # noqa: F811
    assert scheduler_main.refresh_instance_statuses() is False

    assert fleet.status_updates == [("bw-first", "up"), ("bw-bad", "down"), ("bw-text", "down"), ("bw-last", "up")]


def test_the_healthcheck_marks_the_bad_rows_down_and_serves_the_others(scheduler_main, fleet, monkeypatch):  # noqa: F811
    warnings = []
    monkeypatch.setattr(scheduler_main.HEALTHCHECK_LOGGER, "warning", lambda message, *a, **k: warnings.append(message))

    scheduler_main.healthcheck_job()

    assert fleet.status_updates == [("bw-first", "up"), ("bw-bad", "down"), ("bw-text", "down"), ("bw-last", "up")]
    assert all(any(name in message for message in warnings) for name in UNUSABLE)

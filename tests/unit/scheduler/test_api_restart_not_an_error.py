"""An API that goes away for a few seconds must not print an ERROR line from the scheduler's poll.

The scheduler polls ``GET /metadata`` every tick and ``GET /system/readonly`` (cached 5 s) to pick its
sleep. Both turn a transport failure into a value (an error string, ``readonly = True``) and the tick
already retries on its own: five consecutive failures are swallowed (``errors`` budget in ``main.py``),
the sixth logs its own ERROR and stops the scheduler. The client used to log ``API unreachable`` at
ERROR on top of that, on every failed attempt. On Linux that is what a ``systemctl restart
bunkerweb-api`` (package upgrade, operator, the integration harness) looks like to a live scheduler,
and the harness fails any spec asserting ``not_log: "❌"`` on ``scheduler.log``.

The client is real, the API is a port nobody listens on, and the logger is a recorder, so what is
asserted is the severity the scheduler's own client really emits.
"""

import socket

import pytest

from api_client import SchedulerApiClient  # type: ignore


class _Recorder:
    def __init__(self):
        self.errors = []
        self.warnings = []

    def error(self, message, *args, **kwargs):
        self.errors.append(str(message))

    def warning(self, message, *args, **kwargs):
        self.warnings.append(str(message))

    def debug(self, *args, **kwargs):
        pass


@pytest.fixture
def dead_api():
    """A client aimed at a closed local port: connection refused, as during an API restart."""
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    client = SchedulerApiClient(f"http://127.0.0.1:{port}", "token", timeout=2)
    client._logger = _Recorder()
    return client


def test_the_metadata_poll_is_not_an_error_while_the_api_restarts(dead_api):
    result = dead_api.get_metadata()

    assert isinstance(result, str) and "Cannot reach API" in result, "the failure must still reach the tick as a string"
    assert dead_api._logger.errors == [], f"the poll logged an ERROR for a retried failure: {dead_api._logger.errors}"
    assert any("API unreachable (GET /metadata)" in line for line in dead_api._logger.warnings), "the failure vanished instead of being downgraded"


def test_the_readonly_probe_is_not_an_error_while_the_api_restarts(dead_api):
    assert dead_api.readonly is True, "an unreadable API keeps reading as read-only, as before"
    assert dead_api._logger.errors == [], f"the probe logged an ERROR for a retried failure: {dead_api._logger.errors}"
    assert any("API unreachable (GET /system/readonly)" in line for line in dead_api._logger.warnings)


def test_the_downgrade_does_not_stick_to_the_client(dead_api):
    dead_api.get_metadata()
    _ = dead_api.readonly

    assert dead_api._expect_errors is False, "expect_errors() leaked out of the metadata/readonly calls"


def test_every_other_call_still_logs_an_error(dead_api):
    """Only the two polled reads are downgraded: a dead API under any other call stays loud."""
    with pytest.raises(Exception):
        dead_api.get_config()

    assert any("API unreachable (GET /global_settings)" in line for line in dead_api._logger.errors)

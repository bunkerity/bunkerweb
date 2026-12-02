"""An unusable log file must not stop the shared logger from starting: it warns once and keeps its other outputs."""

import logging
import runpy
from pathlib import Path
from unittest.mock import MagicMock

import pytest

LOGGER = Path(__file__).resolve().parents[3] / "src/common/utils/logger.py"


@pytest.fixture
def load_logging(monkeypatch):
    configured = MagicMock()
    monkeypatch.setattr(logging, "basicConfig", configured)
    for name in ("setLoggerClass", "addLevelName"):
        monkeypatch.setattr(logging, name, lambda *args, **kwargs: None)
    monkeypatch.setattr("logging.handlers.SysLogHandler", MagicMock())

    def load(**env):
        for key, value in env.items():
            monkeypatch.setenv(key, value)
        return runpy.run_path(str(LOGGER)), configured

    return load


@pytest.mark.parametrize(
    ("log_types", "expected_handlers"),
    [("file", {"stderr"}), ("file stderr", {"stderr"}), ("file syslog", {"syslog"})],
)
def test_unusable_file_destination_warns_once_and_preserves_handlers(load_logging, caplog, tmp_path, log_types, expected_handlers):
    target = tmp_path / "missing" / "app.log"
    namespace, configured = load_logging(LOG_TYPES=log_types, LOG_FILE_PATH=str(target), LOG_SYSLOG_ADDRESS="/dev/log")

    assert set(namespace["log_types"]) == expected_handlers
    assert configured.call_args.kwargs["handlers"] == [entry["handler"] for entry in namespace["log_types"].values()]
    (warning,) = [record.message for record in caplog.records if record.name == "LOGGER_SETUP"]
    assert str(target) in warning
    assert "Logs will not be written to file" in warning


def test_usable_file_destination_still_works(load_logging, tmp_path):
    target = tmp_path / "app.log"
    namespace, _ = load_logging(LOG_TYPES="file", LOG_FILE_PATH=str(target))
    assert set(namespace["log_types"]) == {"file"}
    namespace["log_types"]["file"]["handler"].close()

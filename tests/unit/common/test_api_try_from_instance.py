"""`API.try_from_instance`: the client of an instance row, or None when the row holds a port nothing can be reached on.

1.6.18 stored `5000x` (SQLite) and `70000` (every engine) in `bw_instances.port`. `API.from_instance` raises
`ValueError` for such a row, and the processes that build a client for every row (UI, jobs run by the scheduler) died
on the first one. The helper logs and skips it; `from_instance` keeps raising for its other callers.
"""

import os
import sys
from pathlib import Path
from unittest.mock import MagicMock

import pytest

ROOT = Path(os.environ.get("BW_C2_SOURCE_ROOT", Path(__file__).resolve().parents[3]))
for _p in (ROOT / "src" / "common" / "api", ROOT / "src" / "common" / "utils"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from API import API  # noqa: E402

GOOD = {"hostname": "bw-ok", "port": 5000, "listen_https": False, "https_port": 5443, "server_name": "bwapi"}
BAD = [{"port": 70000}, {"port": "5000x"}, {"port": 0}, {"listen_https": True, "https_port": 0}, {"listen_https": True, "https_port": 70000}]


@pytest.mark.parametrize("columns", BAD)
def test_from_instance_still_raises_for_its_other_callers(columns):
    with pytest.raises(ValueError):
        API.from_instance({**GOOD, "hostname": "bw-bad", **columns})


@pytest.mark.parametrize("columns", BAD)
def test_an_unusable_row_gives_none_and_one_log_line_naming_the_instance(columns):
    logger = MagicMock()

    assert API.try_from_instance({**GOOD, "hostname": "bw-bad", **columns}, logger=logger) is None

    message = logger.warning.call_args.args[0]
    assert "bw-bad" in message and "port" in message


def test_a_usable_row_gives_the_same_client_as_from_instance_and_logs_nothing():
    logger = MagicMock()

    api = API.try_from_instance(GOOD, token="t", logger=logger)

    assert api is not None and api.endpoint == API.from_instance(GOOD, token="t").endpoint == "http://bw-ok:5000/"
    logger.warning.assert_not_called()


def test_without_a_logger_the_row_is_still_skipped():
    assert API.try_from_instance({**GOOD, "port": 70000}) is None

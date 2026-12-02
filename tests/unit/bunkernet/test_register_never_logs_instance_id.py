"""The BunkerNet instance ID authenticates this instance to the BunkerNet API: no log line of the register job carries it
(dev 37d889dd8, ported). Log files are readable by more people than the cache is, and old ones outlive a rotation."""

import ast
import sys
from datetime import datetime, timezone
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock, patch

import pytest

REGISTER = Path(__file__).resolve().parents[3] / "src/common/core/bunkernet/jobs/bunkernet-register.py"
INSTANCE_ID = "sample-registration-credential"


def _run(cache, reply, logger):
    job = Mock()
    job.get_cache.side_effect = cache.get
    job.cache_file.side_effect = lambda name, data: (cache.__setitem__(name, data) or True, "")
    job.del_cache.side_effect = lambda name: (cache.pop(name, None) is not None, "")
    stubs = {name: ModuleType(name) for name in ("bunkernet", "jobs", "logger")}
    stubs["bunkernet"].register = Mock(return_value=reply)
    stubs["jobs"].Job = Mock(return_value=job)
    stubs["logger"].getLogger = Mock(return_value=logger)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 10, 16, 12, tzinfo=timezone.utc)

    with patch.dict(sys.modules, stubs), patch.dict("os.environ", {"MULTISITE": "no", "USE_BUNKERNET": "yes"}), patch("datetime.datetime", Clock):
        with pytest.raises(SystemExit) as result:
            exec(compile(REGISTER.read_text(), str(REGISTER), "exec"), {"__file__": str(REGISTER)})
    return result.value.code


def _info_calls():
    return [
        node
        for node in ast.walk(ast.parse(REGISTER.read_text(encoding="utf-8")))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "info" and getattr(node.func.value, "id", "") == "LOGGER"
    ]


def test_the_register_job_still_logs_its_outcome():
    assert any("registered on BunkerNet API" in ast.unparse(call.args[0]) for call in _info_calls())


def test_no_info_line_formats_a_value():
    for call in _info_calls():
        assert not [node for node in ast.walk(call) if isinstance(node, ast.FormattedValue)], f"line {call.lineno}: {ast.unparse(call)}"


@pytest.mark.parametrize(
    "existing,status,result,expected",
    [(False, 200, "ok", 1), (True, 200, "ok", 0), (False, 500, "ko", 2), (False, 200, "ko", 2)],
    ids=["registers", "already-registered", "http-error", "refused"],
)
def test_registration_logs_do_not_contain_the_instance_id(existing, status, result, expected):
    cache = {"instance.id": INSTANCE_ID.encode()} if existing else {}
    logger = Mock()

    assert _run(cache, (True, status, {"result": result, "data": INSTANCE_ID}), logger) == expected
    assert logger.mock_calls
    assert all(INSTANCE_ID not in str(call) for call in logger.mock_calls)


def test_an_exception_message_never_reaches_the_log():
    """`register()` raising is the path that used to format the exception text (and a traceback) into the log."""
    logger = Mock()
    job = Mock()
    job.get_cache.return_value = None
    stubs = {name: ModuleType(name) for name in ("bunkernet", "jobs", "logger")}
    stubs["bunkernet"].register = Mock(side_effect=RuntimeError(INSTANCE_ID))
    stubs["jobs"].Job = Mock(return_value=job)
    stubs["logger"].getLogger = Mock(return_value=logger)

    with patch.dict(sys.modules, stubs), patch.dict("os.environ", {"MULTISITE": "no", "USE_BUNKERNET": "yes"}):
        with pytest.raises(SystemExit) as result:
            exec(compile(REGISTER.read_text(), str(REGISTER), "exec"), {"__file__": str(REGISTER)})

    assert result.value.code == 2
    assert logger.mock_calls
    assert all(INSTANCE_ID not in str(call) for call in logger.mock_calls)

"""The BunkerNet instance ID authenticates this instance to the BunkerNet API: no log line of the register job carries it."""

import ast
from pathlib import Path
from unittest.mock import Mock

import pytest

from test_registration_retry import _run

REGISTER = Path(__file__).resolve().parents[3] / "src/common/core/bunkernet/jobs/bunkernet-register.py"


def _info_calls():
    return [
        node
        for node in ast.walk(ast.parse(REGISTER.read_text(encoding="utf-8")))
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == "info" and getattr(node.func.value, "id", "") == "LOGGER"
    ]


def test_the_register_job_still_logs_its_outcome():
    messages = [ast.unparse(call.args[0]) for call in _info_calls()]
    assert any("registered on BunkerNet API" in message for message in messages)


def test_no_info_line_formats_the_instance_id():
    for call in _info_calls():
        formatted = [node for node in ast.walk(call) if isinstance(node, ast.FormattedValue)]
        assert not formatted, f"line {call.lineno} formats a value into a log line: {ast.unparse(call)}"


@pytest.mark.parametrize("existing,status,result,expected", [(False, 200, "ok", 1), (True, 200, "ok", 0), (False, 500, "ko", 2), (False, 200, "ko", 2)])
def test_registration_logs_do_not_contain_the_instance_id(existing, status, result, expected):
    instance_id = "sample-registration-credential"
    cache = {"instance.id": instance_id.encode()} if existing else {}
    logger = Mock()
    assert _run(cache, (True, status, {"result": result, "data": instance_id}), logger=logger)[0] == expected
    assert logger.mock_calls
    assert all(instance_id not in str(call) for call in logger.mock_calls)

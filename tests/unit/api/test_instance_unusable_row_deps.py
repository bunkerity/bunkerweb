"""A stored instance row with an unusable API port must not turn an API answer into a 500 (BW-2919).

1.6.18 stored ports such as `5000x` and `70000`. `get_api_for_hostname` built a client straight from the row, so ping, health, reload
and stop raised `ValueError`; the broadcast caller dropped the row without a word.
"""

import ast
from pathlib import Path
from unittest.mock import Mock

import pytest
from API import API  # type: ignore
from ApiCaller import ApiCaller  # type: ignore
from fastapi import HTTPException

DEPS = Path(__file__).resolve().parents[3] / "src" / "api" / "app" / "deps.py"


def _row(hostname, port=5000):
    return {"hostname": hostname, "port": port, "https_port": 5443, "listen_https": False, "server_name": "bwapi"}


def _load(db, logger):
    tree = ast.parse(DEPS.read_text(encoding="utf-8"))
    functions = [node for node in tree.body if isinstance(node, ast.FunctionDef)]
    namespace = {"API": API, "ApiCaller": ApiCaller, "HTTPException": HTTPException, "LOGGER": logger, "get_db": lambda **_: db, "api_config": Mock()}
    exec(compile(ast.Module(body=functions, type_ignores=[]), str(DEPS), "exec"), namespace)  # noqa: S102
    return namespace


@pytest.mark.parametrize("bad_port", ["5000x", 70000])
def test_a_row_that_cannot_be_dialled_is_refused_with_a_409_naming_the_instance(bad_port):
    db = Mock()
    db.get_instance.return_value = _row("bw-bad", bad_port)

    with pytest.raises(HTTPException) as refused:
        _load(db, Mock())["get_api_for_hostname"]("bw-bad")

    assert refused.value.status_code == 409
    assert "bw-bad" in refused.value.detail


def test_the_broadcast_serves_the_other_rows_and_logs_the_one_it_skips():
    db, logger = Mock(), Mock()
    db.get_instances.return_value = [_row("bw-1"), _row("bw-bad", "5000x"), _row("bw-3")]

    caller = _load(db, logger)["get_instances_api_caller"]()

    assert [api.endpoint for api in caller.apis] == ["http://bw-1:5000/", "http://bw-3:5000/"]
    assert any("bw-bad" in str(call) for call in logger.warning.call_args_list)

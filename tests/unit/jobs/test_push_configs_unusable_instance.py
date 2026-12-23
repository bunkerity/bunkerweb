"""push-configs: one instance row with an unusable API port must not fail the whole push round (dev 332de6616, P-SCHED-PORTS).

1.6.18 stored ports such as `5000x` and `70000`. `_build_api_caller` turned each row into an `API` with
`API.from_instance`, which raises `ValueError` for them, so the exception left the job (exit 2) before a single healthy
instance was contacted. `API.try_from_instance` logs the row and skips it.
"""

import ast
from pathlib import Path
from unittest.mock import Mock

import pytest
from API import API  # type: ignore
from ApiCaller import ApiCaller  # type: ignore

JOB = Path(__file__).resolve().parents[3] / "src/common/core/jobs/jobs/push-configs.py"


def _build_api_caller(logger):
    tree = ast.parse(JOB.read_text())
    function = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "_build_api_caller")
    namespace = {"API": API, "ApiCaller": ApiCaller, "getenv": lambda *_: None, "LOGGER": logger, "_PUBLICATION_OWNER": None}
    exec(compile(ast.Module(body=[function], type_ignores=[]), str(JOB), "exec"), namespace)  # noqa: S102
    return namespace["_build_api_caller"]


def _row(hostname, port):
    return {"hostname": hostname, "port": port, "https_port": 5443, "listen_https": False, "server_name": "bwapi"}


@pytest.mark.parametrize("bad_port", ["5000x", 70000, 0, "abc"])
def test_a_row_with_an_unusable_port_is_skipped_and_the_healthy_rows_are_kept(bad_port):
    logger = Mock()
    caller = _build_api_caller(logger)([_row("bw-1", 5000), _row("bw-bad", bad_port), _row("bw-3", 5000)])
    assert [api.endpoint.rstrip("/") for api in caller.apis] == ["http://bw-1:5000", "http://bw-3:5000"]
    assert logger.warning.call_count == 1 and "bw-bad" in logger.warning.call_args.args[0]


def test_the_hostname_filter_still_applies_and_a_bad_row_outside_it_is_never_looked_at():
    logger = Mock()
    caller = _build_api_caller(logger)([_row("bw-1", 5000), _row("bw-bad", "5000x")], hostnames={"bw-1"})
    assert [api.endpoint.rstrip("/") for api in caller.apis] == ["http://bw-1:5000"]
    logger.warning.assert_not_called()

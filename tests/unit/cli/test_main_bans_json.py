"""`bwcli bans --json` through main.py: stdout holds only the document, stderr only the error, and the exit status says which."""

import json
import os
import runpy
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

ROOT = Path(__file__).resolve().parents[3]
for _p in (ROOT / "src" / "common" / "cli", ROOT / "src" / "common" / "api", ROOT / "src" / "common" / "utils", ROOT / "src" / "common" / "db"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import CLI as cli_module  # noqa: E402
import logger  # noqa: E402

BAN = {
    "ip": "192.0.2.1",
    "country": "unknown",
    "date": 0,
    "exp": 0,
    "permanent": True,
    "reason": "manual",
    "service": "bwcli",
    "ban_scope": "global",
    "kind": "ban",
}


def run_main(monkeypatch, capsys, argv, case="bans"):
    instance = object.__new__(cli_module.CLI)
    instance.apis = [] if case == "no_instances" else [Mock()]
    instance._CLI__terminal_width = 80
    instance._CLI__db = None
    instance._CLI__redis = None
    log = Mock()
    log.info.side_effect = lambda message: print(f"[CLI] {message}")
    log.error.side_effect = lambda message: print(f"[CLI] {message}", file=sys.stderr)
    instance._CLI__logger = log
    instance.send_to_apis = Mock(return_value=(True, {"instance": {"data": [] if case == "empty" else [BAN]}}))
    if case == "no_instances":
        instance.send_to_apis.return_value = True, {}
    elif case == "api_failure":
        instance.send_to_apis.return_value = False, None
    elif case == "api_exception":
        instance.send_to_apis.side_effect = RuntimeError("backend unavailable")
    elif case == "redis_failure":
        instance._CLI__redis = Mock()
        instance._CLI__redis.scan_iter.side_effect = RuntimeError("redis unavailable")
    constructor = Mock(return_value=instance)
    if case == "init_exception":
        constructor.side_effect = RuntimeError("initialization failed")
    monkeypatch.setattr(cli_module, "CLI", constructor)
    monkeypatch.setattr(logger, "getLogger", lambda _: log)
    monkeypatch.setattr(sys, "argv", argv)
    monkeypatch.setattr(sys, "path", sys.path.copy())
    monkeypatch.setattr(os, "_exit", sys.exit)
    with pytest.raises(SystemExit) as raised:
        runpy.run_path(str(ROOT / "src/common/cli/main.py"), run_name="__main__")
    return raised.value.code, capsys.readouterr()


@pytest.mark.parametrize("case", ["bans", "empty"])
def test_json_success_prints_only_the_document(monkeypatch, capsys, case):
    code, captured = run_main(monkeypatch, capsys, ["bwcli", "bans", "--json"], case)
    assert code == 0
    assert json.loads(captured.out) == {"instance": [] if case == "empty" else [BAN]}
    assert captured.err == ""


@pytest.mark.parametrize("case", ["api_failure", "api_exception", "redis_failure", "init_exception"])
def test_json_failure_prints_only_an_error_on_stderr(monkeypatch, capsys, case):
    code, captured = run_main(monkeypatch, capsys, ["bwcli", "bans", "--json"], case)
    assert code != 0
    assert captured.out == ""
    assert captured.err
    assert "\x1b" not in captured.err
    assert "CLI command status" not in captured.err


def test_without_the_flag_the_listing_keeps_its_status_line(monkeypatch, capsys):
    code, captured = run_main(monkeypatch, capsys, ["bwcli", "bans"])
    assert code == 0
    assert "CLI command status" in captured.out


def test_json_with_no_source_at_all_prints_an_empty_object(monkeypatch, capsys):
    """1.7 does not guard `not self.apis` in bans(): the listing is database-first, so no instance is not an error."""
    code, captured = run_main(monkeypatch, capsys, ["bwcli", "bans", "--json"], "no_instances")
    assert code == 0
    assert json.loads(captured.out) == {}

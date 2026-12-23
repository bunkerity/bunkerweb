"""The environment of a `bwcli` plugin command: published in one step, and the caller's is back afterwards.

`os.environ` writes one variable at a time and glibc searches the whole list for each, so the 90,000 variables of 200 services cost
50 to 56 s per command. The first test counts the libc calls instead of timing them.
"""

import os
import sys
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock

import pytest

_ROOT = Path(__file__).resolve().parents[3]
for _p in (_ROOT / "src" / "common" / name for name in ("cli", "api", "utils", "db")):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

import CLI as CLI_MODULE  # noqa: E402

SERVICES_CONFIG = {f"app{index}.example.com_USE_BLACKLIST": "yes" for index in range(3000)}


def _run_command(monkeypatch, tmp_path, body, variables):
    """Run `body` as the plugin command `demo:show`; return what `bwcli` answers and what the command saw."""
    probe = ModuleType("_probe")
    probe.seen = {}
    monkeypatch.setitem(sys.modules, "_probe", probe)
    command = tmp_path / "bwcli" / "show.py"
    command.parent.mkdir()
    command.write_text(f"import os, sys\nfrom _probe import seen\nseen.update(os.environ)\n{body}\n")
    cli = object.__new__(CLI_MODULE.CLI)
    cli._CLI__variables, cli._CLI__db, cli._CLI__logger = variables, None, Mock()
    cli._CLI__terminal_width = 80
    ok, _ = cli._CLI__exec_plugin_module(command, tmp_path, "demo", "show", debug=True, extra_args=["--a", "b"])
    return ok, probe.seen


def test_a_plugin_command_environment_is_not_written_one_variable_at_a_time(monkeypatch, tmp_path):
    calls = {"putenv": 0, "unsetenv": 0}

    def counting(name, real):
        def call(*args):
            calls[name] += 1
            return real(*args)

        return call

    monkeypatch.setenv("SHADOWED", "process")
    before = dict(os.environ)
    with monkeypatch.context() as patched:
        patched.setattr(os, "putenv", counting("putenv", os.putenv))
        patched.setattr(os, "unsetenv", counting("unsetenv", os.unsetenv))
        ok, seen = _run_command(patched, tmp_path, "", {**SERVICES_CONFIG, "SHADOWED": "stored"})

    assert calls == {"putenv": 0, "unsetenv": 0}
    assert ok and seen == {**SERVICES_CONFIG, **before, "LOG_LEVEL": "DEBUG", "CLI_EXTRA_ARGS": "--a b"}
    assert dict(os.environ) == before


@pytest.mark.parametrize(
    ("body", "succeeds"),
    (
        ("sys.exit(0)", True),
        ("sys.exit(3)", False),
        ("raise RuntimeError('command failed')", False),
        ("os.environ['LEFT_BY_COMMAND'] = '1'\ndel os.environ['SHADOWED']", True),
        ("os.environ.clear()", True),
    ),
)
def test_the_callers_environment_is_back_whatever_the_command_did(monkeypatch, tmp_path, body, succeeds):
    monkeypatch.setenv("SHADOWED", "process")
    before = list(os.environb.items())

    ok, _ = _run_command(monkeypatch, tmp_path, body, {"www.example.com_USE_BLACKLIST": "yes"})

    assert ok is succeeds
    assert list(os.environb.items()) == before

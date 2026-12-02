"""#4249: certbot runs the manual auth and cleanup hooks through a shell, so the hook script's `#!/usr/bin/env python3` shebang resolves to the system python.

On RHEL 9 that is Python 3.9, which cannot import the bundled SQLAlchemy: HTTP-01 issuance failed. The hooks must run under the interpreter that runs the job (`sys.executable`).

`certbot-new.py` is a script (importing it runs it), so only its definitions are loaded, as in `test_certbot_new_readiness_gate.py`.
"""

import ast
import shlex
import subprocess
import sys
from pathlib import Path
from types import ModuleType
from unittest.mock import MagicMock, Mock, patch

import pytest

ROOT = Path(__file__).resolve().parents[3]
CERTBOT_NEW = ROOT / "src" / "common" / "core" / "letsencrypt" / "jobs" / "certbot-new.py"


def _load_definitions():
    tree = ast.parse(CERTBOT_NEW.read_text(encoding="utf-8"), filename=str(CERTBOT_NEW))
    tree.body = [node for node in tree.body if isinstance(node, (ast.Import, ast.ImportFrom, ast.FunctionDef, ast.Assign))]
    stubs = {name: MagicMock() for name in ("API", "ApiCaller", "certbot_concurrency", "letsencrypt_utils", "requests", "logger", "common_utils")}
    stubs["logger"].getLogger = Mock(return_value=Mock())
    module = ModuleType("bw_certbot_new_hooks")
    module.__dict__["__file__"] = str(CERTBOT_NEW)
    with patch.dict(sys.modules, stubs):
        exec(compile(tree, str(CERTBOT_NEW), "exec"), module.__dict__)  # noqa: S102
    return module


MODULE = _load_definitions()
HOOKS = (("--manual-auth-hook", "certbot-auth.py"), ("--manual-cleanup-hook", "certbot-cleanup.py"))


@pytest.mark.parametrize("interpreter", [sys.executable, "/opt/bw python/bin/python3.11"])
def test_a_hook_command_names_the_scheduler_interpreter_and_survives_a_shell(monkeypatch, tmp_path, interpreter):
    monkeypatch.setattr(MODULE, "sys_executable", interpreter)
    monkeypatch.setattr(MODULE, "JOBS_PATH", tmp_path / "jobs dir")
    for _, script in HOOKS:
        assert shlex.split(MODULE.hook_command(script)) == [interpreter, str(tmp_path / "jobs dir" / script)]


def test_a_hook_command_really_runs_under_that_interpreter_through_a_shell(monkeypatch, tmp_path):
    (tmp_path / "hook.py").write_text("import sys\nprint(sys.executable)\n", encoding="utf-8")
    monkeypatch.setattr(MODULE, "JOBS_PATH", tmp_path)
    out = subprocess.run(["sh", "-c", MODULE.hook_command("hook.py")], capture_output=True, text=True, check=True).stdout.strip()  # noqa: S603
    assert out == sys.executable


def test_certbot_new_passes_both_hooks_through_hook_command():
    """The call site: a bare script path in the command line is the defect."""
    tree = ast.parse(CERTBOT_NEW.read_text(encoding="utf-8"))
    values = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.List):
            for flag, value in zip(node.elts, node.elts[1:]):
                if isinstance(flag, ast.Constant) and flag.value in dict(HOOKS):
                    values[flag.value] = ast.unparse(value)
    assert values == {flag: f"hook_command('{script}')" for flag, script in HOOKS}

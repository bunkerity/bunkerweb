"""Our Python programs are started with the running interpreter, never by their path or a bare `python3`.

On a native package the bundled compiled modules are built for one Python version (3.12 on Fedora 44), and the
`#!/usr/bin/env python3` line of a program picks the distribution's `python3`, which may differ or be absent.
"""

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[3] / "src"
FOLDERS = ("api", "autoconf", "common", "scheduler", "ui", "worker")
LAUNCHERS = {"run", "subprocess_run", "Popen", "call", "check_call", "check_output"}
INTERPRETERS = {"sys_executable", "sys.executable", "executable"}


def _launches():
    """(file, argv) of every process launch whose argv is written as a list."""
    for folder in FOLDERS:
        for path in sorted((SRC / folder).rglob("*.py")):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if not isinstance(node, ast.Call) or not node.args or not isinstance(node.args[0], ast.List):
                    continue
                name = node.func.id if isinstance(node.func, ast.Name) else getattr(node.func, "attr", "")
                if name in LAUNCHERS and node.args[0].elts:
                    yield path.relative_to(SRC).as_posix(), [ast.unparse(element) for element in node.args[0].elts]


def test_python_programs_run_under_the_current_interpreter():
    programs, wrong = set(), []
    for path, argv in _launches():
        if any(".py'" in element for element in argv[:2]):
            programs.add(path)
            if argv[0] not in INTERPRETERS:
                wrong.append((path, argv[0]))
        if argv[0] in ("'python'", "'python3'"):
            wrong.append((path, argv[0]))
    # The scan must keep seeing the known launches, or it proves nothing
    assert {"common/core/jobs/jobs/push-configs.py", "scheduler/main.py"} <= programs
    assert wrong == []

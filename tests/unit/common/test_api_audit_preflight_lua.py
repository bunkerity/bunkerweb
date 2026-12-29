"""``check_audit_storage`` in ``api.lua``: the ModSecurity audit preflight the instance API runs (port of dev 4b00bfb15).

``POST /reload`` and ``POST /confs`` run ``modsecurity_audit.py`` against the live (or the staged)
``variables.env`` before they touch nginx. The helper must answer "valid" ONLY for the script's exact success
line: an empty read, a traceback or a refusal all mean "do not reload". Runs the real function through the ``lua``
binary with ``io.popen`` replaced, the way ``test_modsecurity_body_reason_lua.py`` runs ``get_reason``.
"""

import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
API_LUA = ROOT / "src" / "bw" / "lua" / "bunkerweb" / "api.lua"

LUA = shutil.which("lua") or shutil.which("lua5.4") or shutil.which("luajit")
needs_lua = pytest.mark.skipif(LUA is None, reason="no lua interpreter on PATH")

SUCCESS = "ModSecurity audit preflight successful\\n"


def function_source() -> str:
    """The shipped bounded runner and the preflight, with the module-level state they read."""
    text = API_LUA.read_text(encoding="utf-8")
    parts = []
    for pattern in (
        r"^local EXIT_MARK = [^\n]*$",
        r"^local timeout_available = nil$.*?^local TIMEOUT_MISS_RECHECK = \d+$",
        r"^local PREFLIGHT_KILL_GRACE = [^\n]*$",
        r"^local function have_timeout\(\)$.*?^end$",
        r"^local function run_bounded\(command, seconds\)$.*?^end$",
        r"^local function check_audit_storage\(variables_path, seconds\)$.*?^end$",
    ):
        chunk = re.search(pattern, text, re.S | re.M)
        assert chunk, f"{pattern} was not found in api.lua -- renamed or restructured?"
        parts.append(chunk.group(0))
    return "\n".join(parts)


def answer(text: str, status: int = 0) -> str:
    """A popen handle whose read() returns what ``( cmd ) ; echo "BW-EXIT:$?"`` would print."""
    return f'return {{ read = function() return "{text}BW-EXIT:{status}\\n" end, close = function() end }}'


def run(popen_body: str, path: str = "/etc/nginx/variables.env", seconds: str = "nil", timeout_binary: bool = True) -> list:
    script = "\n".join(
        [
            "local commands = {}",
            f"local execute = function() return {0 if timeout_binary else 1} end",
            f"io.popen = function(command) commands[#commands + 1] = command; {popen_body} end",
            function_source(),
            f'local valid, detail, timed_out = check_audit_storage("{path}", {seconds})',
            'print(tostring(valid), (detail or ""):gsub("\\n", "|"), commands[1] or "", tostring(timed_out))',
        ]
    )
    result = subprocess.run([str(LUA), "-"], input=script, capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stdout + result.stderr
    valid, detail, command, timed_out = result.stdout.rstrip("\n").split("\t")
    return [valid, detail, command, timed_out]


@needs_lua
class TestCheckAuditStorage:
    def test_the_exact_success_line_is_valid(self):
        valid, detail, command, timed_out = run(answer(SUCCESS))
        assert valid == "true"
        assert detail.startswith("ModSecurity audit preflight successful")
        assert "BW-EXIT" not in detail, "the exit marker is bookkeeping, not part of the answer"
        assert timed_out == "nil"
        assert "/usr/share/bunkerweb/utils/modsecurity_audit.py" in command
        assert "'/etc/nginx/variables.env'" in command
        assert "2>&1 )" in command, "stderr must reach the answer, it carries the reason"

    def test_a_refusal_is_invalid_and_carries_the_reason(self):
        refusal = "ModSecurity audit preflight failed: MODSECURITY_SEC_AUDIT_LOG_STORAGE_DIR is required\\n"
        valid, detail = run(answer(refusal, 1))[:2]
        assert valid == "false"
        assert "is required" in detail

    @pytest.mark.parametrize("text", ["", "Traceback (most recent call last):\\n", "ModSecurity audit preflight successful\\nextra\\n"])
    def test_anything_but_the_success_line_is_invalid(self, text):
        assert run(answer(text))[0] == "false"

    def test_a_missing_interpreter_is_invalid(self):
        valid, detail = run("return nil")[:2]
        assert valid == "false"
        assert "cannot run" in detail

    def test_the_staged_path_is_passed_through(self):
        command = run(answer(SUCCESS), "/etc/nginx/.bw-staging/variables.env")[2]
        assert "'/etc/nginx/.bw-staging/variables.env'" in command

    def test_a_time_limit_wraps_the_script_in_timeout(self):
        command = run(answer(SUCCESS), seconds="7.9")[2]
        assert command.startswith("( timeout -k 1 7 bash -c ")

    def test_without_a_time_limit_or_a_timeout_binary_the_script_runs_unwrapped(self):
        assert "timeout" not in run(answer(SUCCESS))[2]
        assert "timeout" not in run(answer(SUCCESS), seconds="7", timeout_binary=False)[2]

    @pytest.mark.parametrize("status", [124, 137])
    def test_a_killed_preflight_is_invalid_and_flagged_as_timed_out(self, status):
        valid, _detail, _command, timed_out = run(answer("", status), seconds="7")
        assert (valid, timed_out) == ("false", "true")


@needs_lua
def test_the_preflight_finds_the_interpreter_without_the_environment(tmp_path):
    """A host upgraded in place keeps its old nginx.conf: its workers have no PYTHON_BIN, and it may have no python3."""
    command = run(answer(SUCCESS))[2]
    assert "PYTHON_BIN" not in command

    root = tmp_path / "usr/share/bunkerweb"
    (root / "helpers").mkdir(parents=True)
    (root / "utils").mkdir()
    (root / "deps/python").mkdir(parents=True)
    (root / "deps/python/_x.cpython-311-x86_64-linux-gnu.so").touch()
    helpers = (ROOT / "src/common/helpers/utils.sh").read_text(encoding="utf-8")
    (root / "helpers/utils.sh").write_text(helpers.replace("/usr/share/bunkerweb", str(root)), encoding="utf-8")
    (tmp_path / "bin").mkdir()
    # The interpreter of the bundled dependencies, found on PATH: it reports what it was asked to run
    (tmp_path / "bin/python3.11").write_text('#!/bin/sh\necho "python3.11 $*"\n', encoding="utf-8")
    (tmp_path / "bin/python3.11").chmod(0o755)

    result = subprocess.run(
        ["/bin/sh", "-c", command.replace("/usr/share/bunkerweb", str(root))],
        capture_output=True,
        text=True,
        check=False,
        env={"PATH": f"{tmp_path}/bin:/usr/local/bin:/usr/bin:/bin"},
    )
    assert f"python3.11 {root}/utils/modsecurity_audit.py /etc/nginx/variables.env\n" in result.stdout, result.stdout + result.stderr
    assert "env PYTHON_BIN;" not in (ROOT / "src/common/confs/nginx.conf").read_text(encoding="utf-8")

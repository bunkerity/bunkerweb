"""The Linux arm must read `error.log` as root inside `bunkerweb-linux`, not as the runner user.

The package ships `/var/log/bunkerweb/error.log` mode 0640 owned by `nginx` on purpose, so the runner's own
`open()` raised PermissionError and every Linux spec with a `log:` action went red (CI run 49341565350, group A).
FreeBSD has no container: the harness owns the file there and still reads it directly.
"""

import importlib.util
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[3] / "tests/utils/logfile.py"


@pytest.fixture
def logfile():
    spec = importlib.util.spec_from_file_location("bw_tests_logfile", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_linux_reads_through_a_root_docker_exec(logfile, monkeypatch):
    calls = []

    def fake_run(command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, stdout="line one\nline two\n", stderr="")

    monkeypatch.setattr(logfile.subprocess, "run", fake_run)

    assert logfile.read_error_log(is_freebsd=False) == ["line one\n", "line two\n"]
    assert calls == [["docker", "exec", "-u", "0", "bunkerweb-linux", "cat", "/var/log/bunkerweb/error.log"]]


def test_linux_read_failure_is_loud(logfile, monkeypatch):
    monkeypatch.setattr(logfile.subprocess, "run", lambda command, **kwargs: subprocess.CompletedProcess(command, 1, stdout="", stderr="No such container"))

    with pytest.raises(RuntimeError, match="No such container"):
        logfile.read_error_log(is_freebsd=False)


def test_freebsd_keeps_the_direct_read(logfile, monkeypatch, tmp_path):
    log = tmp_path / "error.log"
    log.write_text("a\nb\n", encoding="utf-8")
    monkeypatch.setattr(logfile, "ERROR_LOG_FILE", log)
    monkeypatch.setattr(logfile.subprocess, "run", lambda *a, **k: pytest.fail("FreeBSD must not shell out"))

    assert logfile.read_error_log(is_freebsd=True) == ["a\n", "b\n"]


def test_get_logs_goes_through_the_helper():
    """`tests.utils` needs docker, kubernetes and dotenv, none of which the unit venv has: check the wiring in source."""
    source = (SCRIPT.parent / "__init__.py").read_text(encoding="utf-8")
    assert "ERROR_LOG_FILE.open" not in source, "get_logs opens the file as the runner user again"
    assert "read_log_file(LINUX_LOG_FILES[log_from], is_freebsd=IS_FREEBSD)" in source

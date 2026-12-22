"""The reload-startup-safety probe counts NGINX starts in `docker logs`, which trails what the container wrote.

CI run 49509506250 (2026-12-15) failed `kept-config-failure` with "fallback notices 1 nginx starts 1" while the
container's own log, dumped in the same job, holds two starts: `docker logs` trailed the container and one early
read stopped between the fallback notice and the second start. The probe must read only once everything the
container wrote is visible.
"""

import importlib.util
import subprocess
from pathlib import Path

import pytest

PROBE = Path(__file__).resolve().parents[3] / "tests/core/reload-startup-safety/probe.py"

# The entrypoint lines of the failing attempt (CI run 49509506250, 10:25:27-28): one preserved start that fails
# init_by_lua, the fallback notice, then the loading configuration's start.
CONTAINER_OUTPUT = [
    "[2026-12-15 10:25:27] - ENTRYPOINT - ℹ️ - Preserving current config on restart, asking the scheduler for the latest one ...",
    "ModSecurity audit preflight successful",
    "[2026-12-15 10:25:27] - ENTRYPOINT - ℹ️ - Starting nginx ...",
    "nginx: [error] init_by_lua error: .../helpers.lua:1219: attempt to index field 'SERVER_NAME' (a nil value)",
    "[2026-12-15 10:25:28] - ENTRYPOINT - ⚠️ - The preserved configuration failed to start nginx (exit status 1), falling back to the loading configuration until the scheduler pushes the latest one ...",
    "[2026-12-15 10:25:28 +0000] [GENERATOR] [77] [ℹ️ ] - Generator started ...",
    "[2026-12-15 10:25:28 +0000] [GENERATOR] [77] [ℹ️ ] - Variables : /tmp/variables.env",
    "[2026-12-15 10:25:28] - ENTRYPOINT - ℹ️ - Starting nginx ...",
]


@pytest.fixture
def probe():
    spec = importlib.util.spec_from_file_location("bw_reload_probe", PROBE)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class LaggingDaemon:
    """Container stdout reaches `docker logs` in order, a couple of lines per read: the syslog driver in front of it is slow."""

    def __init__(self, written, per_read=2):
        self.written = list(written)
        self.delivered = 5  # everything up to the fallback notice is already visible
        self.per_read = per_read
        self.reads = 0

    def __call__(self, *argv, check=True):
        if argv[0] == "exec" and argv[-1].endswith("> /proc/1/fd/1"):
            self.written.append(argv[-1].split()[1])  # the marker the probe echoes through PID 1
            return subprocess.CompletedProcess(argv, 0, stdout="", stderr="")
        assert argv[0] == "logs", argv
        self.reads += 1
        self.delivered = min(len(self.written), self.delivered + self.per_read) if self.reads > 1 else self.delivered
        return subprocess.CompletedProcess(argv, 0, stdout="\n".join(self.written[: self.delivered]) + "\n", stderr="")


def test_every_start_is_counted_although_docker_logs_lags(probe, monkeypatch):
    daemon = LaggingDaemon(CONTAINER_OUTPUT)
    monkeypatch.setattr(probe, "docker", daemon)
    monkeypatch.setattr(probe.time, "sleep", lambda seconds: None)

    text = probe.logs_since(0)

    assert text.count("The preserved configuration failed to start nginx") == 1
    assert text.count("Starting nginx ...") == 2


def test_a_container_that_never_shows_the_marker_is_loud(probe, monkeypatch):
    # docker logs that never catches up must fail the probe, not return a short text to be miscounted
    daemon = LaggingDaemon(CONTAINER_OUTPUT, per_read=0)
    monkeypatch.setattr(probe, "docker", daemon)
    monkeypatch.setattr(probe.time, "sleep", lambda seconds: None)
    clock = iter(range(0, 1000, 30))
    monkeypatch.setattr(probe.time, "monotonic", lambda: next(clock))

    with pytest.raises(SystemExit, match="did not deliver"):
        probe.logs_since(0, timeout=60)

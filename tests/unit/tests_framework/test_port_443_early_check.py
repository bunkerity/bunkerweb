"""A runner listener on tcp/443 must fail the job before the stack starts, and the Linux arm must name port holders.

GitHub's `outbound-proxy` sits on 127.0.0.2:443 on some hosted VMs (actions/runner-images#15496); CI run 49509506250 lost
eight jobs to it, the Linux ones only after a 300 s health wait that printed no holder.
"""

import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SCRIPTS = ROOT / "tests/scripts"

OUTBOUND = 'LISTEN 0 4096 127.0.0.2:443 0.0.0.0:* users:(("outbound-proxy",pid=1993,fd=4))\n'
DOCKER_PROXY = 'LISTEN 0 4096 0.0.0.0:443 0.0.0.0:* users:(("docker-proxy",pid=4552,fd=8))\n'
# A [::1]:443 listener does not stop a 0.0.0.0:443 bind, and the Linux arm runs with USE_IPV6=no.
IPV6_ONLY = 'LISTEN 0 4096 [::1]:443 [::]:* users:(("outbound-proxy",pid=1993,fd=4))\n'


def _run(tmp_path, ss_output):
    """Run the function with a fake `ss` and `docker` (and a passthrough `sudo`) first on PATH."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    (tmp_path / "ss.out").write_text(ss_output, encoding="utf-8")
    # Like the real `ss -4`, the fake lists no IPv6 socket when it is given -4; every call's arguments are recorded.
    (bin_dir / "ss").write_text(
        f'#!/bin/sh\necho "$@" >> "{tmp_path}/ss.args"\nfor a; do [ "$a" = -4 ] && {{ grep -v "\\[" "{tmp_path}/ss.out" || true; exit 0; }}; done\ncat "{tmp_path}/ss.out"\n',
        encoding="utf-8",
    )
    (bin_dir / "sudo").write_text('#!/bin/sh\nshift\nexec "$@"\n', encoding="utf-8")
    (bin_dir / "docker").write_text(f'#!/bin/sh\necho "$@" >> "{tmp_path}/docker.args"\n', encoding="utf-8")
    for name in ("ss", "sudo", "docker"):
        (bin_dir / name).chmod(0o755)
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "TESTS_REDIS_PORT": "1"}
    return subprocess.run(
        # `trap - EXIT`: utils.sh arms the stack teardown on source, which is not under test here
        ["bash", "-c", "source tests/scripts/utils.sh; trap - EXIT; fail_if_port_443_held", "test", "linux", "core"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
    )


def test_runner_listener_fails_and_is_named(tmp_path):
    result = _run(tmp_path, OUTBOUND)
    assert result.returncode == 1
    assert "outbound-proxy" in result.stdout and "127.0.0.2:443" in result.stdout
    calls = (tmp_path / "ss.args").read_text(encoding="utf-8").splitlines()
    assert calls and all(call.split()[0] == "-4" for call in calls), calls


@pytest.mark.parametrize("output", ["", DOCKER_PROXY, IPV6_ONLY])
def test_free_port_our_own_docker_proxy_or_ipv6_only_listener_passes(tmp_path, output):
    result = _run(tmp_path, output)
    assert result.returncode == 0
    assert result.stdout == ""


def test_running_the_check_tears_no_stack_down(tmp_path):
    """utils.sh arms a teardown when sourced, run on a non-zero exit: the held-port case ran `docker compose down -v` on the host."""
    _run(tmp_path, OUTBOUND)
    calls = tmp_path / "docker.args"
    assert not calls.exists(), calls.read_text(encoding="utf-8")


def test_wiring_in_start_and_wait():
    start = (SCRIPTS / "start.sh").read_text(encoding="utf-8")
    assert "fail_if_port_443_held || exit 1" in start
    assert start.index("fail_if_port_443_held") < start.index("docker compose -f tests/docker/docker-compose.bunkerweb.yml up -d")

    wait = (SCRIPTS / "wait.sh").read_text(encoding="utf-8")
    linux = wait.index("Linux stack is not healthy after")
    assert "log_port_holders" in wait[linux : wait.index("systemd PID 1 journal", linux)], "the Linux arm names no port holder"

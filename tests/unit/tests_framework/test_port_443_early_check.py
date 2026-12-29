"""A runner listener on 127.0.0.2:443 must not stop a test stack: every stack takes 443 on 127.0.0.1 only.

GitHub's `outbound-proxy` sits on 127.0.0.2:443 on some hosted VMs (actions/runner-images#15496). A 0.0.0.0:443 bind fails
there, a 127.0.0.1:443 bind does not. The compose stacks publish on 127.0.0.1 (test_stack_ports_are_loopback.py); the Linux
arm shares the host network, so its NGINX and the haproxy of an example have to be told. A listener that does collide with
127.0.0.1:443 still fails the job before the stack starts.
"""

import logging
import os
import subprocess
import sys
from pathlib import Path
from shutil import copytree

import pytest
from jinja2 import Environment

ROOT = Path(__file__).resolve().parents[3]
SCRIPTS = ROOT / "tests/scripts"
sys.path.insert(0, str(ROOT / "tests" / "utils"))

import example  # noqa: E402

OUTBOUND = 'LISTEN 0 4096 127.0.0.2:443 0.0.0.0:* users:(("outbound-proxy",pid=1993,fd=4))\n'
WILDCARD = 'LISTEN 0 511 0.0.0.0:443 0.0.0.0:* users:(("nginx",pid=812,fd=6))\n'
LOOPBACK = 'LISTEN 0 511 127.0.0.1:443 0.0.0.0:* users:(("nginx",pid=812,fd=6))\n'
DOCKER_PROXY = 'LISTEN 0 4096 127.0.0.1:443 0.0.0.0:* users:(("docker-proxy",pid=4552,fd=8))\n'
# A [::1]:443 listener does not stop an IPv4 bind.
IPV6_ONLY = 'LISTEN 0 4096 [::1]:443 [::]:* users:(("outbound-proxy",pid=1993,fd=4))\n'


def _call(tmp_path, function, fakes):
    """Run one utils.sh function with the fake commands first on PATH."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(exist_ok=True)
    for name, body in fakes.items():
        (bin_dir / name).write_text(body, encoding="utf-8")
        (bin_dir / name).chmod(0o755)
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "TESTS_REDIS_PORT": "1"}
    return subprocess.run(
        # `trap - EXIT`: utils.sh arms the stack teardown on source, which is not under test here
        ["bash", "-c", f"source tests/scripts/utils.sh; trap - EXIT; {function}", "test", "linux", "core"],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
    )


def _run(tmp_path, ss_output):
    (tmp_path / "ss.out").write_text(ss_output, encoding="utf-8")
    fakes = {
        # Like the real `ss -4`, the fake lists no IPv6 socket when it is given -4; every call's arguments are recorded.
        "ss": f'#!/bin/sh\necho "$@" >> "{tmp_path}/ss.args"\nfor a; do [ "$a" = -4 ] && {{ grep -v "\\[" "{tmp_path}/ss.out" || true; exit 0; }}; done\ncat "{tmp_path}/ss.out"\n',
        "sudo": '#!/bin/sh\nshift\nexec "$@"\n',
        "docker": f'#!/bin/sh\necho "$@" >> "{tmp_path}/docker.args"\n',
    }
    return _call(tmp_path, "fail_if_port_443_held", fakes)


@pytest.mark.parametrize("output", [WILDCARD, LOOPBACK], ids=["wildcard", "loopback"])
def test_listener_that_collides_with_our_bind_fails_and_is_named(tmp_path, output):
    result = _run(tmp_path, output)
    assert result.returncode == 1
    assert "nginx" in result.stdout and output.split()[3] in result.stdout
    calls = (tmp_path / "ss.args").read_text(encoding="utf-8").splitlines()
    assert calls and all(call.split()[0] == "-4" for call in calls), calls


@pytest.mark.parametrize("output", ["", OUTBOUND, DOCKER_PROXY, IPV6_ONLY], ids=["free", "runner-proxy", "docker-proxy", "ipv6-only"])
def test_listener_that_does_not_collide_passes(tmp_path, output):
    result = _run(tmp_path, output)
    assert result.returncode == 0
    assert result.stdout == ""


def test_running_the_check_tears_no_stack_down(tmp_path):
    """utils.sh arms a teardown when sourced, run on a non-zero exit: the held-port case ran `docker compose down -v` on the host."""
    _run(tmp_path, WILDCARD)
    calls = tmp_path / "docker.args"
    assert not calls.exists(), calls.read_text(encoding="utf-8")


def _move_https(tmp_path):
    """Run linux_https_on_loopback against a copy of the shipped templates, standing in for the test container."""
    confs, var_tmp = tmp_path / "confs", tmp_path / "var-tmp"
    if not confs.exists():
        copytree(ROOT / "src/common/confs", confs)
    var_tmp.mkdir(exist_ok=True)
    docker = f"""#!{sys.executable}
import subprocess, sys
script = sys.argv[-1].replace("/usr/share/bunkerweb/confs", "{confs}").replace("/var/tmp/bunkerweb", "{var_tmp}")
sys.exit(subprocess.call(["sh", "-c", script]))
"""
    return _call(tmp_path, "linux_https_on_loopback", {"docker": docker}), confs, var_tmp


def test_linux_templates_take_443_on_loopback_and_nothing_else(tmp_path):
    (tmp_path / "var-tmp").mkdir()
    kept_config_marker = tmp_path / "var-tmp" / "tmp.env"
    kept_config_marker.touch()

    result, confs, _ = _move_https(tmp_path)

    assert result.returncode == 0, result.stdout + result.stderr
    # A config rendered before the edit must not be kept: NGINX cannot reload from 0.0.0.0:443 to 127.0.0.1:443.
    assert not kept_config_marker.exists()

    environment = Environment()
    listens = []
    for template in confs.rglob("*.conf"):
        text = template.read_text(encoding="utf-8")
        environment.parse(text)
        listens += [line.strip() for line in text.splitlines() if line.strip().startswith("listen {{") and ":{{ port }}" in line]
    assert len(listens) >= 5, listens
    for line in listens:
        directive = line.split(":{{ port }}")[0] + ":{{ port }};"
        for port, address in (("443", "127.0.0.1"), (443, "127.0.0.1"), ("80", "0.0.0.0"), ("8443", "0.0.0.0")):
            assert environment.from_string(directive).render(port=port) == f"listen {address}:{port};", line

    # A second start (full clean) finds the templates done and keeps the config rendered from them.
    kept_config_marker.touch()
    again, _, _ = _move_https(tmp_path)
    assert again.returncode == 0, again.stdout + again.stderr
    assert kept_config_marker.exists()


def test_linux_templates_that_no_longer_match_fail_the_job(tmp_path):
    (tmp_path / "confs").mkdir()
    (tmp_path / "confs" / "server.conf").write_text("listen {{ address }}:{{ port }};\n", encoding="utf-8")

    result, _, _ = _move_https(tmp_path)

    assert result.returncode == 1
    assert "Failed to move port 443" in result.stdout


def test_linux_example_front_proxy_takes_443_on_loopback(tmp_path, monkeypatch):
    """proxy-protocol installs haproxy on the host network: its wildcard bind collides like NGINX's."""
    monkeypatch.chdir(ROOT)
    monkeypatch.setattr(example, "STACK_DIR", tmp_path / "stack")
    monkeypatch.setattr(example, "STACK_MARKER", tmp_path / "stack.txt")
    example.materialise(logging.getLogger(__name__), "proxy-protocol", "Linux", "tests")

    haproxy = tmp_path / "haproxy.cfg"
    haproxy.write_text((tmp_path / "stack" / "haproxy.cfg").read_text(encoding="utf-8"), encoding="utf-8")
    setup = (tmp_path / "stack" / "setup-linux.sh").read_text(encoding="utf-8")
    edits = [line for line in setup.splitlines() if line.startswith("sed -i") and "haproxy.cfg" in line]
    subprocess.run(["sh", "-ec", "\n".join(edits).replace("/etc/haproxy/haproxy.cfg", str(haproxy))], check=True)

    binds = [line.split()[1] for line in haproxy.read_text(encoding="utf-8").splitlines() if line.strip().startswith("bind ")]
    assert binds == ["*:80", "127.0.0.1:443"]


def test_wiring_in_start_and_wait():
    start = (SCRIPTS / "start.sh").read_text(encoding="utf-8")
    stack_up = start.index("docker compose -f tests/docker/docker-compose.bunkerweb.yml up -d")
    assert "fail_if_port_443_held || exit 1" in start
    assert start.index("fail_if_port_443_held") < stack_up
    # Before any Linux unit starts.
    assert "linux_https_on_loopback || exit 1" in start
    assert start.index("linux_https_on_loopback") < start.index("docker exec -u 0 bunkerweb-linux systemctl start bunkerweb")

    wait = (SCRIPTS / "wait.sh").read_text(encoding="utf-8")
    linux = wait.index("Linux stack is not healthy after")
    assert "log_port_holders" in wait[linux : wait.index("systemd PID 1 journal", linux)], "the Linux arm names no port holder"

"""The bunkerweb test container logs through Docker's syslog driver, so a sink must answer on that address for every spec.

Without one, Docker's log copier stalls on each line it cannot send, the container's stderr pipe fills, and every NGINX worker
blocks in pipe_write: requests hang for seconds (`curl` code 000) while the workers log nothing. `redis;cluster_slot_migration`
failed that way on 2026-12-14 and 2026-12-21, because only the crowdsec specs started the sink.
"""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
BUILD = (ROOT / "tests/scripts/build.sh").read_text(encoding="utf-8")
COMPOSE = (ROOT / "tests/docker/docker-compose.bunkerweb.yml").read_text(encoding="utf-8")
SYSLOG = (ROOT / "tests/misc/docker/syslog.yml").read_text(encoding="utf-8")


def _guard_of_the_syslog_start() -> str:
    lines = BUILD.splitlines()
    pull = next(i for i, line in enumerate(lines) if 'robust_docker_pull "tests/misc/docker/syslog.yml"' in line)
    return next(line for line in reversed(lines[:pull]) if line.lstrip().startswith("if "))


def test_the_sink_address_is_the_one_the_syslog_container_takes():
    address = re.search(r'syslog-address:\s*"udp://([0-9.]+):\d+"', COMPOSE)
    assert address and f"ipv4_address: {address.group(1)}" in SYSLOG


def test_the_sink_starts_for_every_docker_arm_whatever_the_spec_holds():
    guard = _guard_of_the_syslog_start()
    assert "crowdsec" not in guard, guard
    assert '"$integration" != "Linux"' in guard and '"$integration" != "All-in-one"' in guard, guard

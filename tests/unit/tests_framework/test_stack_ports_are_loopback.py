"""Test stacks publish their ports on 127.0.0.1 only.

On a host with a public address, scanners reached a stack's `:80` in the middle of a run and changed the CrowdSec
decisions the spec was asserting on. The Swarm stacks are left out: `docker stack deploy` cannot bind a host address.
"""

import re
from pathlib import Path

TESTS = Path(__file__).resolve().parents[2]
# A short-syntax port with no host address in front, or a long-syntax one.
UNBOUND = re.compile(r"""^\s*(?:-\s+["']?(?:\d+(?:-\d+)?|\$\{[^}]*\}):\d+(?:-\d+)?(?:/(?:tcp|udp))?["']?\s*(?:#.*)?$|published:)""")


def test_no_test_stack_publishes_on_every_interface():
    files = [path for path in TESTS.rglob("*.yml") if path.relative_to(TESTS).parts[0] not in ("unit", "swarm")]
    assert TESTS / "docker/docker-compose.bunkerweb.yml" in files
    unbound = [
        f"{path.relative_to(TESTS)}:{number}: {line.strip()}"
        for path in files
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1)
        if UNBOUND.match(line)
    ]
    assert not unbound, unbound

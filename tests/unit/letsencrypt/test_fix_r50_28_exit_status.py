"""FIX-R50-28 item 2: one service issued while another failed is a failure that changed material (exit 3), not exit 2.

`certbot-new.py` is a script (importing it runs it), so the `if pending_services:` block, which holds the loops and the exit status, is cut out of its syntax tree and executed with fakes
for everything it calls. The two loops (concurrent, sequential) are the real ones.
"""

import ast
import builtins
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from unittest.mock import MagicMock

import pytest

ROOT = Path(__file__).resolve().parents[3]
JOBS = ROOT / "src" / "common" / "core" / "letsencrypt" / "jobs"


def _block(script):
    tree = ast.parse((JOBS / script).read_text(encoding="utf-8"))
    nodes = [n for n in ast.walk(tree) if isinstance(n, ast.If) and isinstance(n.test, ast.Name) and n.test.id == "pending_services"]
    assert len(nodes) == 1
    node = ast.Module(body=[nodes[0]], type_ignores=[])
    ast.fix_missing_locations(node)
    return node


def _run_pending(outcomes, concurrent, persisted=None):
    """Run the real `if pending_services:` block; `outcomes` maps a service to whether `generate_certificate` succeeds (True) or fails (False or an exception)."""
    node = _block("certbot-new.py")
    names = {n.id for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
    namespace = {name: MagicMock() for name in names if not hasattr(builtins, name)}

    def generate(service, config, env, *args):
        outcome = outcomes[service]
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    pending = [(service, {"acme_server": "letsencrypt"}) for service in outcomes]
    namespace.update(
        {
            "status": 0,
            "concurrent_requests": concurrent,
            "pending_services": pending,
            "services": {service: config for service, config in pending},
            "generate_certificate": generate,
            "persist_issued_certificate": ((lambda service: persisted.append(service) or True) if persisted is not None else MagicMock()),
            "ThreadPoolExecutor": ThreadPoolExecutor,
            "as_completed": as_completed,
            "effective_cpu_count": lambda: 2,
            "ensure_accounts": lambda *a, **k: True,
            "ensure_zerossl_accounts": lambda *a, **k: True,
            "cmd_env": {},
            "Set": set,
            "Tuple": tuple,
        }
    )
    exec(compile(node, "certbot-new.py", "exec"), namespace)  # noqa: S102
    return namespace["status"]


@pytest.mark.parametrize("concurrent", [True, False], ids=["concurrent", "sequential"])
class TestMixedIssuance:
    def test_one_issued_and_one_failed_exits_3_and_persists_the_issued_one(self, concurrent):
        persisted = []
        assert _run_pending({"a.example": True, "b.example": False}, concurrent, persisted) == 3
        assert persisted == ["a.example"]

    def test_the_order_does_not_matter(self, concurrent):
        assert _run_pending({"b.example": False, "a.example": True}, concurrent) == 3

    def test_an_exception_counts_as_a_failure(self, concurrent):
        assert _run_pending({"a.example": True, "b.example": RuntimeError("boom")}, concurrent) == 3

    def test_nothing_issued_and_a_failure_is_still_2(self, concurrent):
        assert _run_pending({"a.example": False, "b.example": False}, concurrent) == 2

    def test_everything_issued_is_still_1(self, concurrent):
        assert _run_pending({"a.example": True, "b.example": True}, concurrent) == 1

    def test_a_single_failure_is_2(self, concurrent):
        assert _run_pending({"a.example": False}, concurrent) == 2

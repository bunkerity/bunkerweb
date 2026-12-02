"""A wildcard group the job refuses is a failure of the run (dev ec205f0fa, the misconfiguration case).

`_determine_wildcard_bases` refuses a group that `*.base` cannot cover and returns an empty set, so the group never becomes a certificate lineage and never reaches `pending_services`.
Nothing used to set the failure bit for it: the job exited as if every service had been handled. The refusal is now collected (only for an activated service) and decides the exit:

- alone: 2 (a run with nothing activated left exits 0 before this)
- next to a service issued in the same run: 3 (the issued certificate is still published)
- next to a service that needed nothing: 2

`certbot-new.py` is a script (importing it runs it), so the functions and the statements under test are cut out of its source and executed with fakes, as in
`test_fix_r50_28_exit_status.py`.
"""

import ast
import builtins
import re
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple, Union
from unittest.mock import MagicMock

import pytest

ROOT = Path(__file__).resolve().parents[3]
CERTBOT_NEW = ROOT / "src" / "common" / "core" / "letsencrypt" / "jobs" / "certbot-new.py"
SOURCE = CERTBOT_NEW.read_text(encoding="utf-8")
TREE = ast.parse(SOURCE)

# Two names of the same zone, one of them deeper than `*.example.com` can cover.
UNCOVERABLE = ["a.example.com", "x.y.example.com"]


class _Logger:
    def __init__(self):
        self.errors: List[str] = []

    def error(self, message):
        self.errors.append(str(message))

    def info(self, _message):
        pass

    def warning(self, _message):
        pass

    def debug(self, _message):
        pass


def _functions(*names, **extra):
    chunks = []
    for name in names:
        found = re.search(rf"^def {name}\(.*?\n(?=\n\ndef |\n\n[A-Za-z_])", SOURCE, re.S | re.M)
        assert found, f"{name} not found in certbot-new.py -- renamed or restructured?"
        chunks.append(found.group(0))
    logger = _Logger()
    namespace = {
        "defaultdict": defaultdict,
        "LOGGER": logger,
        "Dict": Dict,
        "List": List,
        "Set": Set,
        "Tuple": Tuple,
        "Union": Union,
        "Optional": Optional,
        **extra,
    }
    exec("\n".join(chunks), namespace)  # noqa: S102  -- the code under test, read from the repo
    return namespace, logger


def _stmt(test_source, body=ast.stmt):
    nodes = [n for n in ast.walk(TREE) if isinstance(n, ast.If) and ast.unparse(n.test) == test_source and isinstance(n.body[-1], body)]
    assert len(nodes) == 1, test_source
    return nodes[0]


def _run(statements, namespace):
    node = ast.Module(body=statements, type_ignores=[])
    ast.fix_missing_locations(node)
    names = {n.id for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
    for name in names:
        if name not in namespace and not hasattr(builtins, name):
            namespace[name] = MagicMock()
    exec(compile(node, "certbot-new.py", "exec"), namespace)  # noqa: S102
    return namespace


def _load_services(services_env, activated):
    """Run the real `load_services` over services whose `SERVER_NAME`s are the lists in `services_env`; the wildcard grouping is the real one."""

    def build_service_config(service):
        base = {"wildcard": True, "activated": activated[service]}
        return services_env[service], base

    namespace, logger = _functions(
        "extract_wildcard_groups",
        "_determine_wildcard_bases",
        "certificate_fingerprint",
        "build_service_entries",
        "load_services",
        build_service_config=build_service_config,
        normalize_server_names=lambda value: set(value.split(",")),
        format_server_names=lambda names: ",".join(sorted(names)),
        IS_MULTISITE=True,
    )
    rejected = set()
    services = namespace["load_services"](" ".join(services_env), rejected)
    return services, rejected, logger


class TestRejectionIsCollected:
    def test_an_activated_refused_group_is_collected_and_logged_once(self):
        services, rejected, logger = _load_services({"app": UNCOVERABLE}, {"app": True})
        assert services == {}
        assert rejected == {"*.example.com"}
        assert len(logger.errors) == 1
        assert "*.example.com" in logger.errors[0] and "x.y.example.com" in logger.errors[0]

    def test_a_service_that_does_not_use_let_s_encrypt_is_not_a_failure(self):
        _, rejected, _ = _load_services({"app": UNCOVERABLE}, {"app": False})
        assert rejected == set()

    def test_a_coverable_group_is_not_collected(self):
        services, rejected, _ = _load_services({"app": ["a.example.com", "b.example.com"]}, {"app": True})
        assert list(services) == ["example.com"]
        assert rejected == set()


def _early_exit(rejected):
    """The check that follows `load_services`: nothing activated left."""
    node = _stmt("not any((service['activated'] for service in services.values()))")
    namespace = {"services": {}, "rejected_groups": set(rejected), "LOGGER": _Logger(), "sys_exit": MagicMock(side_effect=SystemExit)}
    namespace["sys_exit"].side_effect = lambda code=0: (_ for _ in ()).throw(SystemExit(code))
    with pytest.raises(SystemExit) as exc:
        _run([node], namespace)
    return exc.value.code


def _pending_then_rejection(outcomes, rejected, concurrent):
    """The `if pending_services:` block with fakes, then the statement that folds the refused groups into the status."""
    pending = [(service, {"acme_server": "letsencrypt"}) for service in outcomes]

    def generate(service, config, env, *args):
        return outcomes[service]

    namespace = {
        "status": 0,
        "concurrent_requests": concurrent,
        "pending_services": pending,
        "services": dict(pending),
        "generate_certificate": generate,
        "persist_issued_certificate": MagicMock(),
        "ThreadPoolExecutor": ThreadPoolExecutor,
        "as_completed": as_completed,
        "effective_cpu_count": lambda: 2,
        "ensure_accounts": lambda *a, **k: True,
        "ensure_zerossl_accounts": lambda *a, **k: True,
        "cmd_env": {},
        "Set": set,
        "Tuple": tuple,
        "rejected_groups": set(rejected),
    }
    statements = [_stmt("pending_services")] if pending else []
    statements.append(_stmt("rejected_groups", ast.AugAssign))
    return _run(statements, namespace)["status"]


def test_alone_exits_2():
    assert _early_exit({"*.example.com"}) == 2


def test_nothing_refused_and_nothing_activated_still_exits_0():
    assert _early_exit(set()) == 0


@pytest.mark.parametrize("concurrent", [True, False], ids=["concurrent", "sequential"])
class TestFinalStatus:
    def test_next_to_a_service_issued_in_the_same_run_exits_3(self, concurrent):
        assert _pending_then_rejection({"ok.example": True}, {"*.example.com"}, concurrent) == 3

    def test_next_to_a_service_that_needed_nothing_exits_2(self, concurrent):
        assert _pending_then_rejection({}, {"*.example.com"}, concurrent) == 2

    def test_next_to_a_failed_service_still_exits_2(self, concurrent):
        assert _pending_then_rejection({"bad.example": False}, {"*.example.com"}, concurrent) == 2

    def test_next_to_an_issued_and_a_failed_service_still_exits_3(self, concurrent):
        assert _pending_then_rejection({"ok.example": True, "bad.example": False}, {"*.example.com"}, concurrent) == 3

    def test_without_a_refusal_the_status_is_unchanged(self, concurrent):
        assert _pending_then_rejection({"ok.example": True}, set(), concurrent) == 1
        assert _pending_then_rejection({}, set(), concurrent) == 0

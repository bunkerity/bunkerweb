"""`API_WHITELIST_IPS` fails closed: a non-empty list with no valid entry denies every client.

`create_app()` opens the database and wires auth, so it is not called. The whitelist block of
`src/api/app/main.py` is lifted by AST (from the `whitelist_networks` declaration to the `if` that
installs the middleware) and run against a small FastAPI app. Entries that parse keep working, an
empty list or a disabled whitelist stays unfiltered, and an all-invalid list must answer 403.
"""

import ast
from ipaddress import IPv4Network, IPv6Network, ip_address, ip_network
from pathlib import Path
from re import split
from traceback import format_exc
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

pytest.importorskip("httpx")

from fastapi import FastAPI, Request  # noqa: E402
from fastapi.responses import JSONResponse  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

MAIN = Path(__file__).resolve().parents[3] / "src" / "api" / "app" / "main.py"


def _whitelist_block():
    tree = ast.parse(MAIN.read_text(encoding="utf-8"))
    create_app = next(n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef) and n.name == "create_app")
    body = create_app.body
    start = next(i for i, n in enumerate(body) if isinstance(n, ast.AnnAssign) and getattr(n.target, "id", "") == "whitelist_networks")
    # The block ends with the `if` that installs the middleware: the first `If` after the parsing one.
    end = next(i for i, n in enumerate(body) if i > start and isinstance(n, ast.If) and "whitelist_middleware" in ast.unparse(n))
    return ast.Module(body=body[start : end + 1], type_ignores=[])


def _app(enabled, entries, logger):
    api_config = SimpleNamespace(whitelist_enabled=enabled, API_WHITELIST_IPS=entries)
    app = FastAPI()

    @app.get("/ping")
    def ping():
        return {"status": "ok"}

    namespace = {
        "app": app,
        "api_config": api_config,
        "LOGGER": logger,
        "split": split,
        "ip_network": ip_network,
        "ip_address": ip_address,
        "IPv4Network": IPv4Network,
        "IPv6Network": IPv6Network,
        "format_exc": format_exc,
        "Request": Request,
        "JSONResponse": JSONResponse,
    }
    exec(compile(_whitelist_block(), str(MAIN), "exec"), namespace)  # noqa: S102
    return app


def _status(app, client_ip):
    return TestClient(app, client=(client_ip, 5000)).get("/ping").status_code


@pytest.mark.parametrize("entries", ["not-an-ip 999.1.1.1", "192.0.2.0/99,2001:db8::/129", "bogus"])
@pytest.mark.parametrize("client_ip", ["192.0.2.5", "127.0.0.1", "::1"])
def test_all_invalid_entries_refuse_every_client(entries, client_ip):
    assert _status(_app(True, entries, Mock()), client_ip) == 403


def test_all_invalid_entries_log_one_startup_error():
    logger = Mock()
    app = _app(True, "not-an-ip 999.1.1.1", logger)
    policy_errors = [c.args[0] for c in logger.error.call_args_list if "no valid" in c.args[0]]
    assert len(policy_errors) == 1
    assert "API_WHITELIST_IPS" in policy_errors[0] and "denied" in policy_errors[0]
    calls_at_startup = logger.error.call_count
    assert _status(app, "192.0.2.5") == 403
    assert logger.error.call_count == calls_at_startup


@pytest.mark.parametrize("client_ip,expected", [("192.0.2.5", 200), ("2001:db8::1", 200), ("198.51.100.1", 403), ("127.0.0.1", 403)])
def test_mixed_entries_keep_the_valid_networks(client_ip, expected):
    assert _status(_app(True, "invalid,192.0.2.0/24 2001:db8::1 999.1.1.1", Mock()), client_ip) == expected


@pytest.mark.parametrize("enabled,entries", [(True, ""), (True, " \t\n"), (False, "invalid"), (False, "192.0.2.0/24")])
def test_empty_or_disabled_whitelist_stays_unfiltered(enabled, entries):
    logger = Mock()
    app = _app(enabled, entries, logger)
    for client_ip in ("198.51.100.1", "127.0.0.1", "::1"):
        assert _status(app, client_ip) == 200
    logger.error.assert_not_called()

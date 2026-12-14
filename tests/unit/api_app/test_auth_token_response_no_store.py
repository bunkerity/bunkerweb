"""The token issued by ``POST /auth`` is never cached: ``Cache-Control: no-store`` and ``Pragma: no-cache``.

`create_app()` opens the database in its lifespan, so the middleware `main.py` really adds is lifted by AST
and mounted on a small FastAPI app, next to the real auth router's path.
"""

import ast
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from test_biscuit_run_limit import VERSION  # noqa: F401 - import bootstrap

MAIN = Path(__file__).resolve().parents[3] / "src" / "api" / "app" / "main.py"
MIDDLEWARE = "no_store_for_token_issuance"


def _middleware_source():
    tree = ast.parse(MAIN.read_text(encoding="utf-8"))
    nodes = [n for n in ast.walk(tree) if isinstance(n, ast.AsyncFunctionDef) and n.name == MIDDLEWARE]
    assert nodes, f"main.py has no {MIDDLEWARE} middleware: the token response is cacheable"
    node = nodes[0]
    assert any("middleware" in ast.unparse(d) for d in node.decorator_list), f"{MIDDLEWARE} is not registered as middleware"
    return ast.unparse(node)


@pytest.fixture
def client():
    from fastapi import Request

    app = FastAPI()
    namespace = {"app": app, "Request": Request}
    exec(compile(_middleware_source(), str(MAIN), "exec"), namespace)  # noqa: S102

    @app.post("/auth")
    def issue():
        return JSONResponse({"status": "success", "token": "t"})

    @app.get("/auth")
    def not_the_issuing_call():
        return JSONResponse({"status": "success"})

    @app.post("/instances")
    def other():
        return JSONResponse({"status": "success"})

    return TestClient(app)


def test_the_token_response_is_not_storable(client):
    response = client.post("/auth")

    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["Pragma"] == "no-cache"


@pytest.mark.parametrize("call", [("get", "/auth"), ("post", "/instances")])
def test_other_responses_are_left_alone(client, call):
    method, path = call

    response = getattr(client, method)(path)

    assert "cache-control" not in response.headers and "pragma" not in response.headers


def test_the_issuing_route_is_still_post_auth():
    """The middleware is keyed on this path: if the router moves, the test above would pass for the wrong route."""
    from app.routers.auth import router

    assert any(route.path == "/auth" and "POST" in route.methods for route in router.routes)

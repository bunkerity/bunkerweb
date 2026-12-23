"""Objects created in the web UI are recorded `ui`; no other caller can claim it.

The real routers on a real FastAPI app, the guard replaced by one that records the credential type as
`auth/guard.py` does, so the dependency order (guard first) is exercised too.
"""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock, patch

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient
from pydantic import ValidationError

ROOT = Path(__file__).resolve().parents[3]


def _guard(request: Request) -> None:
    request.state.auth_admin = True
    request.state.auth_credential = request.headers.get("x-credential", "bearer")


def _load_router(name: str, db: Mock):
    package = "bw_created_method"
    names = {key: ModuleType(key) for key in (package, f"{package}.routers", f"{package}.auth", f"{package}.auth.guard", f"{package}.utils")}
    for key in (package, f"{package}.routers", f"{package}.auth"):
        names[key].__path__ = []
    names[f"{package}.auth.guard"].guard = _guard
    names[f"{package}.utils"].get_db = lambda: db
    with patch.dict(sys.modules, names):
        spec = importlib.util.spec_from_file_location(f"{package}.routers.{name}", ROOT / "src" / "api" / "app" / "routers" / f"{name}.py")
        module = importlib.util.module_from_spec(spec)
        # Pydantic resolves the request models' annotations through the module's own entry.
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    "credential,claimed,recorded",
    [("bearer", "ui", "ui"), ("bearer", None, "api"), ("basic", "ui", "api"), ("biscuit", "ui", "api")],
)
def test_only_the_web_ui_credential_records_ui(credential, claimed, recorded):
    db = Mock()
    db.create_resource_group.return_value = ""
    db.checked_changes.return_value = ""
    app = FastAPI()
    app.include_router(_load_router("resource_groups", db).router)

    body = {"id": "office", "name": "office"} | ({"method": claimed} if claimed else {})
    response = TestClient(app).post("/resource_groups", json=body, headers={"x-credential": credential})

    assert response.status_code == 201, response.text
    assert db.create_resource_group.call_args.kwargs["method"] == recorded


def test_no_other_method_can_be_claimed():
    app = FastAPI()
    db = Mock()
    app.include_router(_load_router("resource_groups", db).router)

    response = TestClient(app).post("/resource_groups", json={"id": "office", "name": "office", "method": "autoconf"})

    assert response.status_code == 422
    db.create_resource_group.assert_not_called()


def test_the_config_and_service_requests_take_the_same_two_values_only():
    spec = importlib.util.spec_from_file_location("bw_created_method_schemas", ROOT / "src" / "api" / "app" / "schemas.py")
    schemas = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = schemas
    spec.loader.exec_module(schemas)

    for model, fields in (
        (schemas.ServiceCreateRequest, {"server_name": "a.example.com"}),
        (schemas.ServiceUpdateRequest, {}),
        (schemas.ConfigCreateRequest, {"type": "http", "name": "x", "data": ""}),
    ):
        assert model(**fields, method="ui").method == "ui"
        with pytest.raises(ValidationError):
            model(**fields, method="wizard")


def test_the_ui_client_says_ui_on_every_create():
    spec = importlib.util.spec_from_file_location("bw_created_method_client", ROOT / "src" / "ui" / "app" / "api_client.py")
    client_module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(client_module)
    client = client_module.ApiClient.__new__(client_module.ApiClient)
    client._post = Mock()
    client._patch = Mock()

    client.create_service("a.example.com")
    client.create_config(service=None, type="http", name="x", data="")
    client.create_resource_group("office", "office")
    client.update_service("a.example.com", variables={"USE_TEMPLATE": "low"})

    assert [call.kwargs["json"]["method"] for call in client._post.call_args_list] == ["ui", "ui", "ui"]
    assert client._patch.call_args.kwargs["json"]["method"] == "ui"

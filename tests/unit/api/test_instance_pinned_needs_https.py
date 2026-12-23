"""`tls_mode=pinned` needs `listen_https`: `API.request()` refuses a pinned client on an http endpoint, so such a row can never be dialled (BW-2919)."""

import ast
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock

import pytest

import schemas
from common_utils import parse_host  # type: ignore

ROUTER = Path(__file__).resolve().parents[3] / "src" / "api" / "app" / "routers" / "instances.py"
PIN = "ab" * 32


class _Response:
    def __init__(self, *, status_code, content):
        self.status_code = status_code
        self.content = content


def _route(name, db):
    tree = ast.parse(ROUTER.read_text(encoding="utf-8"))
    function = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == name)
    function.decorator_list = []
    module = ModuleType(f"instances_{name}")
    module.__dict__.update(
        JSONResponse=_Response,
        InstanceCreateRequest=schemas.InstanceCreateRequest,
        InstanceUpdateRequest=schemas.InstanceUpdateRequest,
        get_db=lambda: db,
        _validate_port=lambda value: value,
        parse_host=parse_host,
        api_config=Mock(internal_api_host_header="bwapi", internal_api_port=5000),
        LOGGER=Mock(),
    )
    exec(compile(ast.Module(body=[function], type_ignores=[]), str(ROUTER), "exec"), module.__dict__)  # noqa: S102
    return module.__dict__[name]


def _db(**stored):
    db = Mock()
    db.get_instance.return_value = {"hostname": "bw-1", **stored} if stored else None
    db.add_instance.return_value = db.update_instance_fields.return_value = ""
    db.get_config.return_value = {}
    return db


@pytest.mark.parametrize("hostname, listen_https", [("bw-1", False), ("bw-1", None), ("https://bw-1", False)])
def test_create_refuses_a_pin_on_an_http_instance_and_writes_nothing(hostname, listen_https):
    db = _db()

    response = _route("create_instance", db)(
        schemas.InstanceCreateRequest(hostname=hostname, listen_https=listen_https, tls_mode="pinned", tls_fingerprint=PIN)
    )

    assert response.status_code == 422 and "listen_https" in response.content["message"]
    db.add_instance.assert_not_called()


@pytest.mark.parametrize("hostname, listen_https", [("bw-1", True), ("https://bw-1", None)])
def test_create_accepts_a_pin_on_an_https_instance(hostname, listen_https):
    db = _db()

    response = _route("create_instance", db)(
        schemas.InstanceCreateRequest(hostname=hostname, listen_https=listen_https, tls_mode="pinned", tls_fingerprint=PIN)
    )

    assert response.status_code == 201
    db.add_instance.assert_called_once()


@pytest.mark.parametrize(
    "stored, change",
    [
        ({"listen_https": False, "tls_mode": "off"}, {"tls_mode": "pinned", "tls_fingerprint": PIN}),  # the stored half is http
        ({"listen_https": True, "tls_mode": "pinned", "tls_fingerprint": PIN}, {"listen_https": False}),  # the stored half is the pin
        ({"listen_https": True, "tls_mode": "off"}, {"listen_https": False, "tls_mode": "pinned", "tls_fingerprint": PIN}),
    ],
)
def test_update_refuses_to_create_the_pair(stored, change):
    db = _db(**stored)

    response = _route("update_instance", db)("bw-1", schemas.InstanceUpdateRequest(**change))

    assert response.status_code == 422 and "listen_https" in response.content["message"]
    db.update_instance_fields.assert_not_called()


@pytest.mark.parametrize(
    "stored, change",
    [
        ({"listen_https": True, "tls_mode": "off"}, {"tls_mode": "pinned", "tls_fingerprint": PIN}),
        ({"listen_https": False, "tls_mode": "off"}, {"listen_https": True, "tls_mode": "pinned", "tls_fingerprint": PIN}),
        ({"listen_https": False, "tls_mode": "pinned", "tls_fingerprint": PIN}, {"tls_mode": "off"}),  # the way out of a stored pair
        ({"listen_https": False, "tls_mode": "pinned", "tls_fingerprint": PIN}, {"name": "renamed"}),  # it creates nothing
    ],
)
def test_update_accepts_what_does_not_create_the_pair(stored, change):
    db = _db(creation_date=None, **stored)

    response = _route("update_instance", db)("bw-1", schemas.InstanceUpdateRequest(**change))

    assert response.status_code == 200
    db.update_instance_fields.assert_called_once()

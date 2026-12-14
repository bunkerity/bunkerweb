"""A service mutation built from a stale snapshot is refused by the API instead of overwriting a newer save.

``POST``, ``PATCH``, ``DELETE`` and ``convert`` on ``/services`` read a full snapshot, edit it and save it back whole: every
ui/api service missing from its ``SERVER_NAME`` is deleted. A save that landed between the read and the write was therefore
silently undone (a lost update). The handlers now read the configuration token first and save with it: a refused save is run
again from a fresh snapshot, three attempts in all, then answered 409 with nothing saved.

Same module-loader pattern as ``test_services_rename_keeps_configs.py``: the REAL handlers against a REAL ``Database``.
"""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock, patch

import pytest

from fixtures.api_utils import load_api_utils
from fixtures.api_utils_pure import add_pure_helpers
from fixtures.seed import seed_multisite, session
import schemas  # type: ignore
from model import Settings  # type: ignore

ROOT = Path(__file__).resolve().parents[3]

OLD = "api.example.com"


class _Router:
    def __init__(self, **_kwargs):
        pass

    def get(self, *_args, **_kwargs):
        return lambda function: function

    post = get
    put = get
    patch = get
    delete = get


class _Response:
    def __init__(self, *, status_code, content):
        self.status_code = status_code
        self.content = content


def _load_router():
    names = {
        "fastapi": ModuleType("fastapi"),
        "fastapi.responses": ModuleType("fastapi.responses"),
        "bw_services": ModuleType("bw_services"),
        "bw_services.routers": ModuleType("bw_services.routers"),
        "bw_services.auth": ModuleType("bw_services.auth"),
        "bw_services.auth.guard": ModuleType("bw_services.auth.guard"),
        "bw_services.schemas": schemas,
        "bw_services.utils": ModuleType("bw_services.utils"),
    }
    names["fastapi"].APIRouter = _Router
    names["fastapi"].Depends = lambda dependency: dependency
    names["fastapi"].Request = object  # only an annotation here: the router tests call the handlers without one
    names["fastapi"].Query = lambda default=..., **_kwargs: default
    names["fastapi.responses"].JSONResponse = _Response
    names["bw_services"].__path__ = []
    names["bw_services.routers"].__path__ = []
    names["bw_services.auth"].__path__ = []
    names["bw_services.auth.guard"].guard = object()
    names["bw_services.utils"].get_db = Mock()
    names["bw_services.utils"].LOGGER = Mock()
    names["bw_services.utils"].reportable_config = load_api_utils().reportable_config
    add_pure_helpers(names["bw_services.utils"])
    http01_spec = importlib.util.spec_from_file_location("bw_services.http01", ROOT / "src" / "api" / "app" / "http01.py")
    http01 = importlib.util.module_from_spec(http01_spec)
    http01_spec.loader.exec_module(http01)
    names["bw_services.http01"] = http01
    with patch.dict(sys.modules, names):
        path = ROOT / "src" / "api" / "app" / "routers" / "services.py"
        spec = importlib.util.spec_from_file_location("bw_services.routers.services", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module


ROUTER = _load_router()

pytestmark = pytest.mark.slow


@pytest.fixture
def live_db(db, monkeypatch):
    """A real Database holding one api-owned service."""
    seed_multisite(db)
    # `get_non_default_settings` materialises `{service}_IS_DRAFT` for every service
    # (config_read.py:185) and the handler ships the snapshot untouched, so save_config validates
    # the key. seed_multisite does not declare it; settings.json:394 does.
    with session(db) as s:
        s.add(Settings(id="IS_DRAFT", name="IS_DRAFT", plugin_id="general", context="multisite", help="h", regex="^(yes|no)$", type="check", default="no"))
    conf = {k: v for k, v in db.get_non_default_settings(methods=False, with_drafts=True).items() if not k.endswith("IS_DRAFT")}
    conf["SERVER_NAME"] = f"{conf['SERVER_NAME']} {OLD}"
    conf[f"{OLD}_USE_REVERSE_PROXY"] = "yes"
    assert not isinstance(db.save_config(conf, "api", changed=True), str)
    monkeypatch.setattr(ROUTER, "get_db", lambda: db)
    return db


def _service_ids(db):
    return {service["id"] for service in db.get_services(with_drafts=True)}


def _rival(db, name):
    """Another caller's complete read-modify-write: it creates a service and commits."""
    token = db.get_config_token()
    conf = db.get_non_default_settings(methods=False, with_drafts=True)
    conf[f"{name}_IS_DRAFT"] = "no"
    conf[f"{name}_SERVER_NAME"] = name
    conf["SERVER_NAME"] = f"{conf['SERVER_NAME']} {name}"
    assert not isinstance(db.save_config(conf, "api", changed=True, config_token=token), str)


@pytest.fixture
def race(live_db, monkeypatch):
    """Make ``rivals`` other saves commit right after the handler read its token and snapshot, one per read."""
    state = {"rivals": 0, "reads": 0}
    original = ROUTER._full_config_snapshot

    def snapshot_then_rival():
        snapshot = original()
        if state["reads"] < state["rivals"]:
            state["reads"] += 1
            _rival(live_db, f"rival{state['reads']}.example.com")
        return snapshot

    monkeypatch.setattr(ROUTER, "_full_config_snapshot", snapshot_then_rival)
    return state


HANDLERS = {
    "patch": lambda: ROUTER.update_service(OLD, schemas.ServiceUpdateRequest(variables={"USE_REVERSE_PROXY": "no"})),
    "post": lambda: ROUTER.create_service(schemas.ServiceCreateRequest(server_name="created.example.com")),
    "convert": lambda: ROUTER.convert_service(OLD, "draft"),
    "delete": lambda: ROUTER.delete_service(OLD),
}


@pytest.mark.parametrize("handler", HANDLERS)
def test_a_save_that_loses_every_attempt_answers_409_and_keeps_the_rival_service(live_db, race, handler):
    race["rivals"] = 3  # a rival commits after each of the three snapshot reads

    response = HANDLERS[handler]()

    assert response.status_code == 409, response.content
    assert response.content["status"] == "error"
    assert "modified by another change" in response.content["message"]
    assert {f"rival{n}.example.com" for n in (1, 2, 3)} <= _service_ids(live_db)
    assert OLD in _service_ids(live_db)
    assert "created.example.com" not in _service_ids(live_db)
    assert live_db.get_non_default_settings(methods=False, with_drafts=True).get(f"{OLD}_USE_REVERSE_PROXY") == "yes"


@pytest.mark.parametrize("handler", HANDLERS)
def test_a_save_that_loses_once_is_run_again_from_a_fresh_snapshot(live_db, race, handler):
    race["rivals"] = 1

    response = HANDLERS[handler]()

    assert response.status_code == 200, response.content
    assert "rival1.example.com" in _service_ids(live_db)  # the rival's service survives the retried save


def test_a_stale_refusal_is_not_a_lock_refusal_or_a_server_error(live_db, race):
    """The text is the contract the 409 is matched on; a plain 500 would read as a bug in the server."""
    race["rivals"] = 3
    response = HANDLERS["patch"]()
    assert response.status_code not in (400, 500)


@pytest.mark.parametrize(("first", "second"), [("pre", "pre_api"), ("pre_api", "pre")], ids=["longer-second", "shorter-second"])
def test_a_service_id_sharing_a_settings_prefix_is_refused_in_both_orders(live_db, first, second):
    """Dev ``79a3ad54d``: ``app`` and ``app_api`` would read each other's ``app_*`` settings."""
    assert ROUTER.create_service(schemas.ServiceCreateRequest(server_name=first)).status_code == 200

    response = ROUTER.create_service(schemas.ServiceCreateRequest(server_name=second))

    assert response.status_code == 400, response.content
    assert response.content["message"] == f"Service IDs {second} and {first} share a settings prefix"
    assert second not in _service_ids(live_db)

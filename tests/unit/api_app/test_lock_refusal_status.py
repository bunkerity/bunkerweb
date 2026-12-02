"""A write the database refused because it could not take a lock answers HTTP 409 from every route.

The writers in ``db_methods/`` answer a refused lock with one retryable sentence (nothing was written, the same
request may be sent again). The routers mapped that text to 500 (``resource_groups``, ``services``,
``global_settings``) or to 400 (``redirects``, ``upstreams``, ``certificates``, ``templates`` and the plugin
routers), so a client could neither tell it from a real failure nor know to retry. One helper
(``app/routers/lock_refusal.py``) recognises the sentences the database layer exports.

Real routers and the real guard; only the database is a fake.

Run with:

    BW_API_APP_LANE=1 .venv-unit/bin/python -m pytest tests/unit/api_app/test_lock_refusal_status.py
"""

import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from test_biscuit_run_limit import VERSION, _KEYPAIR  # noqa: E402,F401  (bootstrap: the guard loads its public key once, at import)

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

import app.auth.guard as guard_mod  # noqa: E402
import app.routers.certificates as certificates_mod  # noqa: E402
import app.routers.global_settings as global_settings_mod  # noqa: E402
import app.routers.redirects as redirects_mod  # noqa: E402
import app.routers.resource_groups as resource_groups_mod  # noqa: E402
import app.routers.services as services_mod  # noqa: E402
import app.routers.templates as templates_mod  # noqa: E402
import app.routers.upstreams as upstreams_mod  # noqa: E402
from db_methods.common import LOCK_REFUSAL_MESSAGES  # type: ignore  # noqa: E402

from db_methods.certificates import RESOURCE_LOCK_ERROR  # type: ignore  # noqa: E402
from db_methods.locations import _LOCATION_LOCK_ERROR  # type: ignore  # noqa: E402
from db_methods.metadata import FAILOVER_LOCK_ERROR  # type: ignore  # noqa: E402
from db_methods.services import SERVICE_LOCK_ERROR  # type: ignore  # noqa: E402

_CORE = Path(__file__).resolve().parents[3] / "src" / "common" / "core"


def _plugin_router(name: str):
    folder = _CORE / name / "api"
    spec = importlib.util.spec_from_file_location(f"bw_lock_status_{name}_api", folder / "router.py", submodule_search_locations=[str(folder)])
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


workflows_mod = _plugin_router("workflows")
selfsigned_mod = _plugin_router("selfsigned")
customcert_mod = _plugin_router("customcert")

ADMIN_TOKEN = "admin-secret-token"
TEXTS = (_LOCATION_LOCK_ERROR, RESOURCE_LOCK_ERROR, SERVICE_LOCK_ERROR, FAILOVER_LOCK_ERROR)


def test_the_helper_knows_every_sentence_the_database_layer_exports():
    assert LOCK_REFUSAL_MESSAGES == set(TEXTS)


@pytest.mark.parametrize(
    "answer",
    [
        "Redirect not found",
        "Could not lock the thing. Retry the operation.",  # a lookalike the database layer never returns
        "An error occurred while saving: Could not lock location writes. Retry the operation.",
        "",
    ],
)
def test_only_the_exported_sentences_are_a_lock_refusal(answer):
    assert not services_mod.is_lock_refusal(answer)


@pytest.mark.parametrize("text", TEXTS)
class TestEveryStatusMapping:
    """One test per place a router turns a database message into a status."""

    @pytest.mark.parametrize("mod", (redirects_mod, upstreams_mod, certificates_mod, workflows_mod, selfsigned_mod, customcert_mod), ids=lambda m: m.__name__)
    def test_the_error_helper_of_a_resource_router(self, mod, text):
        assert mod._error(text).status_code == 409

    @pytest.mark.parametrize("mod", (redirects_mod, upstreams_mod, certificates_mod, workflows_mod), ids=lambda m: m.__name__)
    def test_a_caller_default_is_overridden_too(self, mod, text):
        # `revoke`, `delete` and the renewals pass 409; `create` and `update` rely on the 400 default.
        assert mod._error(text, 400).status_code == 409
        assert mod._error(text, 500).status_code == 409

    def test_resource_groups(self, text):
        assert resource_groups_mod._error_response(text).status_code == 409

    def test_templates(self, text):
        assert templates_mod._error_status(text) == 409

    def test_the_services_save(self, text, monkeypatch):
        monkeypatch.setattr(services_mod, "get_db", lambda: SimpleNamespace(save_config=lambda *a, **k: text))
        response = services_mod._persist_config({})
        assert response.status_code == 409
        assert response.body and text in response.body.decode()


class TestTheStatusStaysWhereItWas:
    @pytest.mark.parametrize("mod", (redirects_mod, upstreams_mod, certificates_mod), ids=lambda m: m.__name__)
    def test_the_other_refusals_keep_their_status(self, mod):
        assert mod._error("Redirect not found").status_code == 404
        assert mod._error("The database is read-only").status_code == 409
        assert mod._error("Something is invalid").status_code == 400

    def test_a_real_failure_is_still_a_500(self, monkeypatch):
        monkeypatch.setattr(services_mod, "get_db", lambda: SimpleNamespace(save_config=lambda *a, **k: "An error occurred while saving"))
        assert services_mod._persist_config({}).status_code == 500
        assert resource_groups_mod._error_response("An error occurred while saving").status_code == 500
        assert templates_mod._error_status("An error occurred while saving") == 500


@pytest.fixture
def client(monkeypatch):
    fake = Mock()
    fake.update_resource_group.return_value = _LOCATION_LOCK_ERROR
    fake.save_config.return_value = _LOCATION_LOCK_ERROR
    fake.get_non_default_settings.return_value = {}
    fake.get_config.return_value = {}  # the stored values a PATCH compares the payload with
    fake.unknown_template_layers.return_value = []
    fake.is_valid_setting.return_value = (True, "")
    fake.delete_services.return_value = SERVICE_LOCK_ERROR
    for module in (resource_groups_mod, global_settings_mod, redirects_mod):
        monkeypatch.setattr(module, "get_db", lambda: fake)
    monkeypatch.setattr(guard_mod, "api_config", SimpleNamespace(API_TOKEN=ADMIN_TOKEN, API_ROOT_PATH=None, openapi_url=None, docs_url=None, redoc_url=None))
    monkeypatch.setattr(global_settings_mod, "_current_api_global_overrides", lambda: ({}, {}))
    app = FastAPI()
    for module in (resource_groups_mod, global_settings_mod, redirects_mod):
        app.include_router(module.router)
    app.include_router(global_settings_mod.config_router)
    client = TestClient(app, client=("127.0.0.1", 50000), headers={"Authorization": f"Bearer {ADMIN_TOKEN}"})
    client.db = fake
    return client


class TestThroughTheRealRoutes:
    def test_patch_resource_group_is_a_409_with_the_retryable_text(self, client):
        response = client.patch("/resource_groups/g1", json={"name": "renamed"})

        assert response.status_code == 409, response.text
        assert response.json() == {"status": "error", "message": _LOCATION_LOCK_ERROR}
        client.db.checked_changes.assert_not_called()  # nothing was written, so no reload was scheduled

    def test_put_global_config_is_a_409(self, client):
        response = client.put("/global_settings/config", json={"config": {"USE_GZIP": "yes"}, "method": "ui"})

        assert response.status_code == 409, response.text
        assert response.json()["message"] == _LOCATION_LOCK_ERROR

    def test_patch_global_settings_is_a_409(self, client):
        response = client.patch("/global_settings", json={"USE_GZIP": "yes"})

        assert response.status_code == 409, response.text
        assert response.json()["message"] == _LOCATION_LOCK_ERROR

    def test_patch_redirect_is_a_409_not_a_400(self, client):
        client.db.update_redirect.return_value = _LOCATION_LOCK_ERROR

        response = client.patch("/redirects/r1", json={"name": "renamed"})

        assert response.status_code == 409, response.text

"""Saving, from the UI, a service that was created through the API.

Two halves of one defect:

* ``routes/services.py`` saves a service under the method that owns it (``override_method``), so an ``api``
  service is sent to the API as ``method="api"``. The API refused that method with a 422 (fixed in
  ``schemas.py``, pinned in ``tests/unit/api/test_global_settings_put_api_method.py``). The route half is pinned
  here so the two sides cannot drift apart again.
* The 422 of FastAPI/pydantic carries ``detail`` as a *list*, which ``_error_detail`` did not read, so the flash
  was the raw JSON body. Every page builds its flash from the same ``ApiClientError`` text, so the fix is in the
  one place that creates it.
"""

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock, patch

import pytest
from ui_data_fakes import MemoryUIData as _FakeData

from app.api_client import ApiClient, ApiClientError

REPO_ROOT = Path(__file__).resolve().parents[3]

# What `PUT /global_settings/config` answered for method `api` before the schema accepted it.
VALIDATION_BODY = {
    "detail": [
        {
            "type": "value_error",
            "loc": ["body", "method"],
            "msg": "Value error, Method 'api' is not allowed for bulk operations. Allowed: autoconf, manual, scheduler, ui, wizard",
            "input": "api",
            "ctx": {"error": {}},
        }
    ]
}


def _response(status, payload):
    resp = Mock()
    resp.status_code = status
    resp.text = json.dumps(payload)
    resp.content = resp.text.encode()
    resp.json = Mock(return_value=payload)
    return resp


@pytest.fixture
def api_client():
    client = ApiClient("http://api.test", "token")
    try:
        yield client
    finally:
        client.session.close()


def _raised(api_client, payload):
    api_client.session = Mock()
    api_client.session.request.return_value = _response(422, payload)
    with pytest.raises(ApiClientError) as excinfo:
        api_client.save_config({"SERVER_NAME": "blog.example.com"}, "api")
    return excinfo.value


def test_a_validation_error_reads_as_a_sentence_with_its_field(api_client):
    error = _raised(api_client, VALIDATION_BODY)

    assert str(error) == "method: Method 'api' is not allowed for bulk operations. Allowed: autoconf, manual, scheduler, ui, wizard"
    assert error.status_code == 422
    assert "{" not in str(error) and "detail" not in str(error)


def test_every_item_of_the_list_is_reported(api_client):
    body = {
        "detail": [
            {"type": "missing", "loc": ["body", "config"], "msg": "Field required", "input": {}},
            {"type": "value_error", "loc": ["body", "draft_settings", "x"], "msg": "Value error, bad draft", "input": 1},
        ]
    }

    assert str(_raised(api_client, body)) == "config: Field required; draft_settings.x: bad draft"


def test_an_item_without_a_location_is_just_its_message(api_client):
    assert str(_raised(api_client, {"detail": [{"msg": "Something is wrong"}]})) == "Something is wrong"


def test_a_detail_list_without_a_readable_message_falls_back_to_the_body(api_client):
    assert "weird" in str(_raised(api_client, {"detail": [{"weird": 1}]}))


def test_the_api_s_own_error_shape_is_untouched(api_client):
    assert str(_raised(api_client, {"status": "error", "message": "Invalid settings: USE_TEMPLATE"})) == "Invalid settings: USE_TEMPLATE"


# --------------------------------------------------------------------------------------
# The route half: an `api` service is saved under `api`
# --------------------------------------------------------------------------------------
def _import_services_module():
    dependencies = ModuleType("app.dependencies")
    dependencies.API_CLIENT = Mock()
    dependencies.BW_CONFIG = Mock()
    dependencies.CONFIG_TASKS_EXECUTOR = Mock()
    dependencies.DATA = Mock()
    dependencies.CORE_PLUGINS_PATH = REPO_ROOT / "src" / "common" / "core"
    qrcode = ModuleType("qrcode")
    qrcode_main = ModuleType("qrcode.main")
    qrcode_main.QRCode = Mock()
    qrcode.main = qrcode_main
    module_name = "app.routes._services_test_api_service_save"
    spec = importlib.util.spec_from_file_location(module_name, REPO_ROOT / "src" / "ui" / "app" / "routes" / "services.py")
    module = importlib.util.module_from_spec(spec)
    stubs = {"app.dependencies": dependencies, "qrcode": qrcode, "qrcode.main": qrcode_main, module_name: module}
    with patch.dict(sys.modules, stubs):
        spec.loader.exec_module(module)
    return module


MODULE = _import_services_module()


@pytest.mark.parametrize("method", ["ui", "api", "wizard"])
def test_the_service_is_saved_under_the_method_that_owns_it(monkeypatch, method):
    """The methods the API must accept for a bulk save are exactly these three: `tests/unit/api/test_schemas.py` pins them."""
    api = Mock()
    api.get_service.return_value = {"SERVER_NAME": {"value": "blog.example.com", "method": method}}
    api.get_configs.return_value = []
    api.get_templates.return_value = {}
    bw_config = Mock()
    bw_config.get_plugins_settings.return_value = {}
    bw_config.check_variables.side_effect = lambda variables, *args, **kwargs: variables
    bw_config.edit_service.return_value = ("Configuration for blog.example.com has been edited.", 0)
    monkeypatch.setattr(MODULE, "API_CLIENT", api)
    monkeypatch.setattr(MODULE, "BW_CONFIG", bw_config)
    monkeypatch.setattr(MODULE, "DATA", _FakeData(TO_FLASH=[]))
    monkeypatch.setattr(MODULE, "wait_applying", lambda: None)

    MODULE.update_service("blog.example.com", {"SERVER_NAME": "blog.example.com", "USE_BROTLI": "yes"}, False, "easy", "", {})

    assert bw_config.edit_service.call_args.kwargs["override_method"] == method

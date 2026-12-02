"""Dev 26b3b3da1 on 1.7: easy mode gives an emptied field the setting's default instead of refusing it.

On a service built from a template the stored value is the template's. Emptying a field whose setting rejects an
empty value posted `""`: `check_variables` refused it, the field fell back to the template value and the save
ended on an error, so the only way back to the default was typing it. The emptied field now takes the default, as
if the user had typed it. A setting that accepts an empty value keeps it, a numbered field is never reset (the base
default would add a second `location /`), and with regex checks off easy mode keeps the empty value.

The page-script half of the dev commit (`shouldSkipUnchangedDefault` in `plugins-settings.js`) has no 1.7
counterpart: the redesigned page posts every field natively, nothing filters out a default-method value.

Loader: `test_service_save_flash_type.py`'s (the real `services.py`, collaborators mocked).
"""

import importlib.util
import sys
from json import loads
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock, patch

import pytest
from ui_data_fakes import MemoryUIData as _FakeData

REPO_ROOT = Path(__file__).resolve().parents[3]


def _import_module(name, relative):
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
    module_name = f"app.routes._{name}"
    spec = importlib.util.spec_from_file_location(module_name, REPO_ROOT / "src" / "ui" / "app" / "routes" / relative)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {"app.dependencies": dependencies, "qrcode": qrcode, "qrcode.main": qrcode_main, module_name: module}):
        spec.loader.exec_module(module)
    return module


SERVICES = _import_module("port34_easy_cleared_services", "services.py")
UTILS = _import_module("port34_easy_cleared_utils", "utils.py")


def real_settings(*names):
    """The shipped definitions (default, regex, type) of the named core settings."""
    core = REPO_ROOT / "src" / "common" / "core"
    catalog = {}
    for manifest in sorted(core.glob("*/plugin.json")):
        catalog.update(loads(manifest.read_text(encoding="utf-8")).get("settings", {}))
    catalog.update(loads((core.parent / "settings.json").read_text(encoding="utf-8")))
    return {name: catalog[name] for name in names}


SETTINGS = real_settings("REVERSE_PROXY_URL", "REVERSE_PROXY_HOST", "MAX_CLIENT_SIZE", "CONTENT_SECURITY_POLICY", "LIMIT_REQ_URL", "SERVER_NAME") | {
    "A_FILE": {"default": "default-content", "regex": r"^[\s\S]+$", "type": "file", "context": "multisite"}
}

SERVICE = "app.example.com"


def _save(monkeypatch, mode="easy", ignore_regex_check=False, **posted):
    """Drive the real `update_service` and return the variables `edit_service` received."""
    api = Mock()
    api.get_service.return_value = {
        "SERVER_NAME": {"value": SERVICE, "method": "ui"},
        "MAX_CLIENT_SIZE": {"value": "64m", "method": "default", "template": "authentik"},
    }
    api.get_configs.return_value = []
    api.get_templates.return_value = {}
    bw_config = Mock()
    bw_config._Config__ignore_regex_check = ignore_regex_check
    bw_config.get_plugins_settings.return_value = SETTINGS
    bw_config.check_variables.side_effect = lambda variables, *args, **kwargs: variables
    bw_config.edit_service.return_value = ("", 0)
    data = _FakeData(TO_FLASH=[])
    monkeypatch.setattr(SERVICES, "API_CLIENT", api)
    monkeypatch.setattr(SERVICES, "BW_CONFIG", bw_config)
    monkeypatch.setattr(SERVICES, "DATA", data)
    monkeypatch.setattr(SERVICES, "wait_applying", lambda: None)

    variables = {"SERVER_NAME": SERVICE, "USE_UI": "no"} | posted
    SERVICES.update_service(SERVICE, variables, False, mode, "", {})

    assert bw_config.edit_service.called, list(data["TO_FLASH"])
    return bw_config.edit_service.call_args.args[1]


def test_a_cleared_field_with_a_non_empty_default_takes_the_default(monkeypatch):
    assert _save(monkeypatch, MAX_CLIENT_SIZE="")["MAX_CLIENT_SIZE"] == "10m"


def test_a_cleared_numbered_field_is_left_for_validation_to_reject(monkeypatch):
    """The base default of REVERSE_PROXY_URL is `/`: giving it to `_1` would add a second `location /`."""
    assert _save(monkeypatch, REVERSE_PROXY_URL_1="")["REVERSE_PROXY_URL_1"] == ""


def test_a_cleared_field_stays_empty_when_regex_checks_are_disabled(monkeypatch):
    assert _save(monkeypatch, ignore_regex_check=True, MAX_CLIENT_SIZE="")["MAX_CLIENT_SIZE"] == ""


def test_a_field_that_accepts_an_empty_value_keeps_it_empty(monkeypatch):
    """An empty CSP is a legal, deliberate value: it must stay reachable in easy mode."""
    assert _save(monkeypatch, CONTENT_SECURITY_POLICY="")["CONTENT_SECURITY_POLICY"] == ""


def test_a_cleared_field_whose_default_is_empty_stays_empty(monkeypatch):
    assert _save(monkeypatch, REVERSE_PROXY_HOST="")["REVERSE_PROXY_HOST"] == ""


def test_a_value_the_user_typed_is_never_replaced(monkeypatch):
    assert _save(monkeypatch, MAX_CLIENT_SIZE="20m")["MAX_CLIENT_SIZE"] == "20m"


@pytest.mark.parametrize("mode", ["advanced", "template"])
def test_the_other_modes_keep_posting_the_empty_value(monkeypatch, mode):
    """Only easy mode substitutes: the other modes show the field as the user left it."""
    assert _save(monkeypatch, mode=mode, MAX_CLIENT_SIZE="")["MAX_CLIENT_SIZE"] == ""


def test_reset_cleared_settings_skips_file_settings_and_unknown_keys():
    variables = {"A_FILE": "", "NOT_A_SETTING": "", "NOT_A_SETTING_1": "", "SERVER_NAME": "", "LIMIT_REQ_URL_3": ""}

    assert UTILS.reset_cleared_settings(variables, SETTINGS) == []
    assert variables == {"A_FILE": "", "NOT_A_SETTING": "", "NOT_A_SETTING_1": "", "SERVER_NAME": "", "LIMIT_REQ_URL_3": ""}


def test_reset_cleared_settings_resets_an_unsuffixed_field_and_reports_it():
    variables = {"LIMIT_REQ_URL": "", "MAX_CLIENT_SIZE": "20m"}

    assert UTILS.reset_cleared_settings(variables, SETTINGS) == ["LIMIT_REQ_URL"]
    assert variables == {"LIMIT_REQ_URL": "/", "MAX_CLIENT_SIZE": "20m"}

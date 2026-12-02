"""A UI user without the `write` permission never receives the stored value of a secret setting (dev 37d889dd8, ported to 1.7).

The UI talks to the API with one administrator identity for every UI user, so the API's own masking
(`caller_may_write`) never fires for a reader: the UI hides the secrets itself. 1.7 already swaps a
`type: password` value for a placeholder on its settings pages (`models/secret_settings.py`, M35);
what a reader still got was every other credential (free-form `*_KEY` / `*_TOKEN`, URL userinfo,
credential headers, header-name and webhook settings), the same values in the JSON and export views,
and template values.

Harness: `app.routes.utils` and the route modules loaded against a stubbed `app.dependencies`
(`test_configs_write_permission.py`'s idiom); `current_user` is patched where `can_view_secrets` reads it.
"""

import importlib.util
import sys
from io import BytesIO
from json import dumps, loads
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from flask import Flask

REPO_ROOT = Path(__file__).resolve().parents[3]
ROUTES = REPO_ROOT / "src" / "ui" / "app" / "routes"

READER = SimpleNamespace(admin=False, list_permissions={"read"}, is_authenticated=True)
WRITER = SimpleNamespace(admin=False, list_permissions={"read", "write"}, is_authenticated=True)

MARK = {
    "password": "MARK-password-9f2a",
    "free_key": "MARK-freekey-41bc",
    "userinfo": "MARK-userinfo-77de",
    "header": "MARK-header-5c31",
    "header_name": "MARK-headername-1a0e",
    "webhook": "MARK-webhook-8d2c",
}

SETTINGS = {
    "SERVER_NAME": {"type": "text", "context": "multisite"},
    "WORKER_PROCESSES": {"type": "text", "context": "global"},
    "REDIS_PASSWORD": {"type": "password", "context": "global"},
    "SESSIONS_SECRET": {"type": "text", "context": "global"},
    "REVERSE_PROXY_HOST": {"type": "text", "context": "multisite", "multiple": "reverse-proxy"},
    "REVERSE_PROXY_HEADERS": {"type": "text", "context": "multisite", "multiple": "reverse-proxy"},
    "BLACKLIST_HEADER_NAME": {"type": "text", "context": "multisite"},
    "WEBHOOK_URL": {"type": "text", "context": "global"},
    "USE_GZIP": {"type": "check", "context": "multisite"},
}

CONFIG = {
    "SERVER_NAME": {"value": "app.example.com", "method": "ui", "default": ""},
    "WORKER_PROCESSES": {"value": "auto", "method": "ui", "default": "auto"},
    "REDIS_PASSWORD": {"value": MARK["password"], "method": "ui", "default": ""},
    "SESSIONS_SECRET": {"value": MARK["free_key"], "method": "ui", "default": ""},
    "app.example.com_REVERSE_PROXY_HOST_1": {"value": f"https://bob:{MARK['userinfo']}@backend.internal:8443", "method": "ui", "default": ""},
    "app.example.com_REVERSE_PROXY_HEADERS_1": {"value": f"Authorization Bearer {MARK['header']};X-Plain ok", "method": "ui", "default": ""},
    "BLACKLIST_HEADER_NAME": {"value": MARK["header_name"], "method": "ui", "default": ""},
    "WEBHOOK_URL": {"value": f"https://hooks.example.com/services/{MARK['webhook']}", "method": "ui", "default": ""},
    "USE_GZIP": {"value": "yes", "method": "ui", "default": "yes"},
}
FLAT = {key: entry["value"] for key, entry in CONFIG.items()}


def _load(route: str, module_name: str) -> ModuleType:
    dependencies = ModuleType("app.dependencies")
    dependencies.API_CLIENT = Mock()
    dependencies.BW_CONFIG = Mock()
    dependencies.BW_CONFIG.get_plugins_settings.return_value = SETTINGS
    dependencies.CONFIG_TASKS_EXECUTOR = Mock()
    dependencies.DATA = Mock()
    dependencies.CORE_PLUGINS_PATH = REPO_ROOT / "src" / "common" / "core"
    qrcode = ModuleType("qrcode")
    qrcode_main = ModuleType("qrcode.main")
    qrcode_main.QRCode = Mock()
    qrcode.main = qrcode_main
    spec = importlib.util.spec_from_file_location(module_name, ROUTES / route)
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {"app.dependencies": dependencies, "qrcode": qrcode, "qrcode.main": qrcode_main, module_name: module}):
        spec.loader.exec_module(module)
    module.deps = dependencies
    return module


@pytest.fixture(scope="module")
def routes_utils():
    return _load("utils.py", "app.routes._reader_masking_utils")


def _as(_module, user):
    """`current_user` is a proxy over flask_login's `_get_user`: patching that one reads the same user in every module."""
    return patch("flask_login.utils._get_user", return_value=user)


def _flat(masked):
    return dumps({key: str(value) for key, value in masked.items()})


# --------------------------------------------------------------------------- #
# the masking helpers
# --------------------------------------------------------------------------- #
def test_a_reader_never_receives_a_credential_of_any_kind(routes_utils):
    with _as(routes_utils, READER):
        masked = routes_utils.mask_secrets(CONFIG)

    text = dumps({key: str(entry["value"]) for key, entry in masked.items()})
    for name, marker in MARK.items():
        assert marker not in text, f"a reader received the {name} secret"
    assert masked["WORKER_PROCESSES"]["value"] == "auto"
    assert masked["USE_GZIP"]["value"] == "yes"
    assert masked["app.example.com_REVERSE_PROXY_HEADERS_1"]["value"].endswith(";X-Plain ok"), "only the credential header is masked"
    assert "backend.internal:8443" in masked["app.example.com_REVERSE_PROXY_HOST_1"]["value"], "only the userinfo of the URL is masked"


def test_a_masked_value_says_it_was_masked(routes_utils):
    with _as(routes_utils, READER):
        masked = routes_utils.mask_secrets(CONFIG)

    assert masked["REDIS_PASSWORD"]["redacted"] is True
    assert isinstance(masked["REDIS_PASSWORD"]["value"], routes_utils.MaskedSetting)
    assert "redacted" not in masked["WORKER_PROCESSES"]
    assert not isinstance(masked["WORKER_PROCESSES"]["value"], routes_utils.MaskedSetting)


def test_a_writer_gets_the_stored_values_untouched(routes_utils):
    with _as(routes_utils, WRITER):
        assert routes_utils.mask_secrets(CONFIG) is CONFIG
        assert routes_utils.mask_secrets(FLAT, flat=True) is FLAT


def test_masking_never_mutates_its_input(routes_utils):
    before = dumps(CONFIG, sort_keys=True)
    with _as(routes_utils, READER):
        routes_utils.mask_secrets(CONFIG)
        routes_utils.mask_secrets(FLAT, flat=True)

    assert dumps(CONFIG, sort_keys=True) == before


def test_the_flat_view_is_masked_the_same_way(routes_utils):
    with _as(routes_utils, READER):
        masked = routes_utils.mask_secrets(FLAT, flat=True)

    assert all(marker not in _flat(masked) for marker in MARK.values())
    assert masked["WORKER_PROCESSES"] == "auto"


def test_an_anonymous_user_is_a_reader(routes_utils):
    with _as(routes_utils, SimpleNamespace(is_authenticated=False, list_permissions={"read", "write"})):
        assert routes_utils.can_view_secrets() is False


def test_a_template_is_masked_and_flagged(routes_utils):
    template = {"id": "t1", "name": "T", "settings": {"SESSIONS_SECRET": MARK["free_key"], "WORKER_PROCESSES": "2"}, "steps": [], "configs": []}
    with _as(routes_utils, READER):
        masked = routes_utils.mask_template(template)

    assert MARK["free_key"] not in dumps(masked)
    assert masked["settings"]["WORKER_PROCESSES"] == "2"
    assert masked["redacted"] is True

    with _as(routes_utils, READER):
        assert "redacted" not in routes_utils.mask_template({"settings": {"WORKER_PROCESSES": "2"}})


def test_the_render_hook_masks_every_context_variable_that_holds_values(routes_utils):
    context = {
        "config": CONFIG,
        "raw_draft_config": CONFIG,
        "template_data": {"settings": {"SESSIONS_SECRET": MARK["free_key"]}},
        "templates": {"t1": {"settings": {"SESSIONS_SECRET": MARK["free_key"]}}},
        "unrelated": "kept",
    }
    with _as(routes_utils, READER):
        routes_utils.mask_render_context(context)

    assert not any(marker in repr(context) for marker in MARK.values())
    assert context["unrelated"] == "kept"


def test_the_render_hook_leaves_a_writers_page_alone(routes_utils):
    context = {"config": CONFIG, "template_data": {"settings": {"SESSIONS_SECRET": MARK["free_key"]}}}
    with _as(routes_utils, WRITER):
        routes_utils.mask_render_context(context)

    assert context["config"] is CONFIG
    assert MARK["free_key"] in repr(context)


def test_a_redacted_value_is_recognised_wherever_it_comes_back(routes_utils):
    redacted = routes_utils.REDACTED

    assert routes_utils.has_redacted_value({"A": "x", "B": redacted})
    assert routes_utils.has_redacted_value({"URL": f"https://bob:{redacted}@host"})
    assert not routes_utils.has_redacted_value({"A": "x", "B": ""})


def test_the_raw_view_turns_a_masked_value_into_a_comment():
    from app.raw_drafts import REDACTED_ENV_PREFIX, MaskedSetting, env_setting_line  # type: ignore

    assert env_setting_line("WORKER_PROCESSES", "auto") == "WORKER_PROCESSES=auto"
    assert env_setting_line("REDIS_PASSWORD", MaskedSetting("[REDACTED]")) == f"{REDACTED_ENV_PREFIX}REDIS_PASSWORD=[REDACTED]"


# --------------------------------------------------------------------------- #
# the routes
# --------------------------------------------------------------------------- #
SERVICE = "app.example.com"


def _app():
    app = Flask(__name__)
    app.secret_key = "test"  # nosec B105 - unit test
    return app


def _body(response):
    if isinstance(response, dict):
        return dumps(response, default=str)
    if isinstance(response, tuple):
        return _body(response[0])
    if hasattr(response, "direct_passthrough"):
        response.direct_passthrough = False
    return response.get_data(as_text=True)


@pytest.fixture(scope="module")
def global_module():
    return _load("global_settings.py", "app.routes._reader_masking_global")


@pytest.fixture(scope="module")
def services_module():
    return _load("services.py", "app.routes._reader_masking_services")


@pytest.fixture(scope="module")
def templates_module():
    return _load("templates.py", "app.routes._reader_masking_templates")


def test_the_global_settings_json_view_masks_a_reader_and_not_a_writer(global_module):
    global_module.API_CLIENT.get_global_settings.return_value = CONFIG

    with _app().test_request_context("/global-settings?as_json=true"):
        for user, expect_secret in ((READER, False), (WRITER, True)):
            with _as(global_module, user):
                body = _body(global_module.global_settings_page.__wrapped__())
            # `type: password` is left out of this view for everyone (M35): the other credentials are what a reader still got
            leaked = [name for name in ("free_key", "userinfo", "header", "header_name", "webhook") if MARK[name] in body]
            assert (leaked == ["free_key", "userinfo", "header", "header_name", "webhook"]) if expect_secret else not leaked, (user, leaked)


def test_the_service_export_masks_a_reader_and_marks_it_as_unimportable(services_module):
    services_module.BW_CONFIG.get_config.return_value = {
        "SERVER_NAME": SERVICE,
        **{f"{SERVICE}_{key.split(SERVICE + '_')[-1]}": value for key, value in FLAT.items() if key.startswith(SERVICE)},
    }

    with _app().test_request_context(f"/services/export?services={SERVICE}"):
        with _as(services_module, READER):
            reader = _body(services_module.services_service_export.__wrapped__())
        with _as(services_module, WRITER):
            writer = _body(services_module.services_service_export.__wrapped__())

    assert MARK["userinfo"] not in reader and MARK["header"] not in reader
    assert "# BUNKERWEB_REDACTED " in reader
    assert MARK["userinfo"] in writer and MARK["header"] in writer
    assert "# BUNKERWEB_REDACTED" not in writer


def test_a_service_import_refuses_what_a_reader_exported(services_module):
    exported = f"# Configuration for {SERVICE}\n# BUNKERWEB_REDACTED {SERVICE}_REVERSE_PROXY_HOST_1=https://[REDACTED]@backend.internal\n"
    services_module.API_CLIENT.readonly = False
    services_module.BW_CONFIG.get_config.return_value = {"SERVER_NAME": ""}
    flashes = []
    services_module.handle_error = lambda message, *args, **kwargs: flashes.append(message) or ("refused", 302)

    with _app().test_request_context("/services/import", method="POST", data={"services_file": (BytesIO(exported.encode()), "services_export.env")}):
        with _as(services_module, WRITER), patch.object(services_module, "is_readonly_request", return_value=False):
            response = services_module.services_service_import.__wrapped__()

    assert response == ("refused", 302)
    assert flashes and "redact" in flashes[0].lower()


def _details():
    return {
        "name": "T",
        "settings": [{"key": "SESSIONS_SECRET", "default": MARK["free_key"]}, {"key": "WORKER_PROCESSES", "default": "2"}],
        "steps": [],
        "configs": [],
    }


def test_the_template_json_view_masks_a_reader_and_not_a_writer(templates_module):
    templates_module.API_CLIENT.get_template.return_value = _details()
    templates_module.BW_CONFIG.get_plugins_settings.return_value = SETTINGS

    with _app().test_request_context("/templates/t1/json"):
        with _as(templates_module, READER):
            reader = _body(templates_module.templates_detail.__wrapped__.__wrapped__("t1"))
        with _as(templates_module, WRITER):
            writer = _body(templates_module.templates_detail.__wrapped__.__wrapped__("t1"))

    assert MARK["free_key"] not in reader
    assert MARK["free_key"] in writer
    assert loads(reader)["template"]["redacted"] is True


def test_a_template_export_masks_a_reader(templates_module):
    package = {"format": "bunkerweb-template/1", "id": "t1", "name": "T", "settings": {"SESSIONS_SECRET": MARK["free_key"], "WORKER_PROCESSES": "2"}}
    templates_module.API_CLIENT.export_template.return_value = package
    templates_module.BW_CONFIG.get_plugins_settings.return_value = SETTINGS

    with _app().test_request_context("/templates/t1/export"):
        with _as(templates_module, READER):
            reader = _body(templates_module.templates_export.__wrapped__("t1"))
        with _as(templates_module, WRITER):
            writer = _body(templates_module.templates_export.__wrapped__("t1"))

    assert MARK["free_key"] not in reader and loads(reader)["settings"]["WORKER_PROCESSES"] == "2"
    assert MARK["free_key"] in writer


def test_a_template_that_carries_a_masked_value_cannot_be_saved(templates_module):
    payload = {"id": "t1", "name": "T", "settings": {"SESSIONS_SECRET": "[REDACTED]"}, "steps": [], "configs": []}
    templates_module.API_CLIENT.readonly = False

    with _app().test_request_context("/templates/create", method="POST", data={"template": dumps(payload)}):
        with _as(templates_module, WRITER):
            response = templates_module.templates_create.__wrapped__.__wrapped__()

    body, status = response
    assert status == 400 and "redact" in _body(body).lower()
    templates_module.API_CLIENT.create_template.assert_not_called()


def test_the_setup_wizard_is_not_prefilled_for_a_reader():
    source = (ROUTES / "setup.py").read_text(encoding="utf-8")

    assert "can_view_secrets()" in source


# --------------------------------------------------------------------------- #
# the wiring
# --------------------------------------------------------------------------- #
def test_a_page_rendered_for_a_reader_is_masked_by_the_render_hook(routes_utils):
    """The hook main.py connects: whatever a route forgot to mask, the page a reader receives holds no credential."""
    from flask import before_render_template, render_template_string

    app = _app()

    @before_render_template.connect_via(app)
    def hook(_app, template, context, **extra):
        routes_utils.mask_render_context(context)

    page = "{{ config['SESSIONS_SECRET']['value'] }}|{{ config['WORKER_PROCESSES']['value'] }}"
    with app.test_request_context("/"):
        with _as(routes_utils, READER):
            reader = render_template_string(page, config=CONFIG)
        with _as(routes_utils, WRITER):
            writer = render_template_string(page, config=CONFIG)

    assert reader == "[REDACTED]|auto"
    assert writer == f"{MARK['free_key']}|auto"


def test_main_connects_the_render_hook_and_the_raw_view_goes_through_env_setting_line():
    main = (REPO_ROOT / "src" / "ui" / "main.py").read_text(encoding="utf-8")
    raw = (REPO_ROOT / "src" / "ui" / "app" / "templates" / "models" / "plugins_settings_raw.html").read_text(encoding="utf-8")

    assert "@before_render_template.connect_via(app)" in main and "mask_render_context(context)" in main
    assert "env_setting_line=env_setting_line" in main
    assert 'setting + "=" +' not in raw, "a RAW line built by hand loses the masked-value comment"

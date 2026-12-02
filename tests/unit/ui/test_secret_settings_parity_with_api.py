"""The API masks every setting the UI reader hook masks (review finding F-API-SEC, 2026-12-02).

The UI reaches the API with one administrator identity, so it masks secrets itself for a user without `write`
(`app/routes/utils.py::mask_secrets`). The API masks them for a caller who may not update settings
(`app/utils.py::redact_secret_settings`). The two rules were written apart: `WHITELIST_HEADER_NAME`, the credential
header names, the webhook URLs and every free-form `*_TOKEN` / `*_SECRET` / `*_KEY` setting came back in clear from the
API while the UI showed `[REDACTED]`.

The test walks the real catalog (`settings.json` and every core `plugin.json`), asks the UI hook which settings it masks
whole, and asserts the API masks each of them too, bare, numbered, and prefixed with a service name. The check runs in both
directions (F2-SECRETS, 2026-12-02: the UI classified with its own rule and left a `file` setting named `CLIENT_PRIVATE_PEM`
readable) and over synthetic plugin settings of each type, since a plugin brings settings the core catalog does not hold. The
credentials inside a value (a header of a header list, URL userinfo, a secret query parameter) are judged by the same functions.
A rule added to one side only turns this red.
"""

import importlib.util
import json
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import MagicMock, Mock, patch

import pytest

from fixtures.api_utils import load_api_utils

REPO_ROOT = Path(__file__).resolve().parents[3]
ROUTES = REPO_ROOT / "src" / "ui" / "app" / "routes"
MARK = "MARK-parity-5b1e"
SERVICE = "app.example.com"
READER = SimpleNamespace(admin=False, list_permissions={"read"}, is_authenticated=True)


def _catalog() -> dict:
    catalog = dict(json.loads((REPO_ROOT / "src" / "common" / "settings.json").read_text()))
    for plugin in sorted((REPO_ROOT / "src" / "common" / "core").glob("*/plugin.json")):
        catalog.update(json.loads(plugin.read_text()).get("settings", {}))
    return catalog


# Settings a plugin defines: one of each type, secret and not, named the way real ones are.
SYNTHETIC = {
    "CLIENT_PRIVATE_PEM": {"type": "file"},
    "PLUGIN_SIGNING_KEY_FILE": {"type": "file"},
    "PLUGIN_CA_BUNDLE": {"type": "file"},
    "PLUGIN_PASSWORD": {"type": "password"},
    "PLUGIN_CLIENT_SECRET": {"type": "text"},
    "PLUGIN_API_TOKEN": {"type": "text"},
    "PLUGIN_SIGNING_KEY": {"type": "text"},
    "PLUGIN_SSL_KEY": {"type": "text"},
    "PLUGIN_CACHE_KEY": {"type": "text"},
    "PLUGIN_BANNER": {"type": "text"},
    "PLUGIN_TOKEN_TTL": {"type": "number"},
    "PLUGIN_TOKEN_MODE": {"type": "select"},
    "PLUGIN_SECRET_ENABLED": {"type": "check"},
    "PLUGIN_SECRETS_LIST": {"type": "multiselect"},
}
CATALOG = {**_catalog(), **SYNTHETIC}


def _load_ui_utils() -> ModuleType:
    dependencies = ModuleType("app.dependencies")
    dependencies.API_CLIENT = Mock()
    dependencies.BW_CONFIG = Mock()
    dependencies.BW_CONFIG.get_plugins_settings.return_value = CATALOG
    dependencies.CONFIG_TASKS_EXECUTOR = Mock()
    dependencies.DATA = Mock()
    dependencies.CORE_PLUGINS_PATH = REPO_ROOT / "src" / "common" / "core"
    qrcode = ModuleType("qrcode")
    qrcode_main = ModuleType("qrcode.main")
    qrcode_main.QRCode = Mock()
    qrcode.main = qrcode_main
    spec = importlib.util.spec_from_file_location("app.routes._parity_utils", ROUTES / "utils.py")
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, {"app.dependencies": dependencies, "qrcode": qrcode, "qrcode.main": qrcode_main, spec.name: module}):
        spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def ui_mask():
    """`mask_secrets` as a reader gets it, over the catalog: `mask(config)` is the masked copy of a `{key: value}` config."""
    routes_utils = _load_ui_utils()

    def mask(config: dict) -> dict:
        with patch("flask_login.utils._get_user", return_value=READER):
            return {key: str(value) for key, value in routes_utils.mask_secrets(config, flat=True, settings=CATALOG).items()}

    return mask


@pytest.fixture(scope="module")
def ui_masked_keys(ui_mask):
    """The keys, among those given, the UI hook masks whole."""
    return lambda keys: {key for key, value in ui_mask({key: MARK for key in keys}).items() if value != MARK}


@pytest.fixture(scope="module")
def ui_masked(ui_masked_keys) -> frozenset:
    """Catalog settings the UI hook masks whole for a reader."""
    return frozenset(ui_masked_keys(list(CATALOG)))


@pytest.fixture(scope="module")
def api_mask():
    """`redact_secret_settings` over a fake database holding the catalog: `mask(config)` is the masked copy of a `{key: value}` config."""
    api_utils = load_api_utils()
    rows = [SimpleNamespace(id=name, type=data.get("type", "text")) for name, data in CATALOG.items()]
    session = MagicMock()
    session.query.return_value.filter.return_value.all.return_value = rows
    db = Mock()
    db._db_session = MagicMock()
    db._db_session.return_value.__enter__.return_value = session
    secret_ids = api_utils.secret_setting_ids(db)
    return lambda config: api_utils.redact_secret_settings(config, secret_ids)


@pytest.fixture(scope="module")
def api_masked_keys(api_mask):
    return lambda keys: {key for key, value in api_mask({key: MARK for key in keys}).items() if value != MARK}


def test_the_ui_masks_something(ui_masked):
    assert {"REDIS_PASSWORD", "WHITELIST_HEADER_NAME"} <= ui_masked


def test_the_api_masks_every_setting_the_ui_masks(ui_masked, api_masked_keys):
    missing = sorted(ui_masked - api_masked_keys(ui_masked))
    assert not missing, f"the UI masks these settings, the API returns them in clear: {missing}"


def test_the_api_masks_them_numbered_and_prefixed(ui_masked, api_masked_keys):
    keys = [f"{SERVICE}_{name}_1" for name in ui_masked] + [f"{name}_2" for name in ui_masked] + [f"{SERVICE}_{name}" for name in ui_masked]
    missing = sorted(set(keys) - api_masked_keys(keys))
    assert not missing, f"not masked once numbered or service-prefixed: {missing[:10]}"


def test_the_reported_setting_is_masked(api_masked_keys):
    assert api_masked_keys(["WHITELIST_HEADER_NAME"]) == {"WHITELIST_HEADER_NAME"}


def _forms(names):
    """Every shape a config key takes: bare, numbered, service-prefixed, both."""
    return [form for name in sorted(names) for form in (name, f"{name}_1", f"{SERVICE}_{name}", f"{SERVICE}_{name}_2")]


def test_the_ui_masks_every_setting_the_api_masks(ui_masked, ui_masked_keys, api_masked_keys):
    """The reverse direction: a setting only the API masks would be shown to a reader of the Web UI."""
    missing = sorted(api_masked_keys(list(CATALOG)) - ui_masked)
    assert not missing, f"the API masks these settings, the UI shows them in clear: {missing}"
    keys = _forms(CATALOG)
    assert sorted(api_masked_keys(keys) - ui_masked_keys(keys)) == []
    assert sorted(ui_masked_keys(keys) - api_masked_keys(keys)) == []


def test_both_sides_mask_the_same_settings_over_the_whole_catalog(ui_masked, api_masked_keys):
    assert sorted(ui_masked ^ api_masked_keys(list(CATALOG))) == []


@pytest.mark.parametrize(
    "name, masked",
    [
        ("CLIENT_PRIVATE_PEM", True),  # a `file` named like a private key
        ("PLUGIN_SIGNING_KEY_FILE", True),
        ("PLUGIN_PASSWORD", True),
        ("PLUGIN_CLIENT_SECRET", True),
        ("PLUGIN_API_TOKEN", True),
        ("PLUGIN_SIGNING_KEY", True),
        ("PLUGIN_CA_BUNDLE", False),  # a `file` that is no key
        ("PLUGIN_SSL_KEY", False),  # a path
        ("PLUGIN_CACHE_KEY", False),  # a cache key template
        ("PLUGIN_BANNER", False),
        ("PLUGIN_TOKEN_TTL", False),  # numbers, flags and selects hold no credential whatever their name
        ("PLUGIN_TOKEN_MODE", False),
        ("PLUGIN_SECRET_ENABLED", False),
        ("PLUGIN_SECRETS_LIST", False),
    ],
)
def test_a_plugin_defined_setting_is_judged_by_its_type_and_name_on_both_sides(name, masked, ui_masked_keys, api_masked_keys):
    for key in _forms([name]):
        assert (key in ui_masked_keys([key])) is masked, f"UI {key}"
        assert (key in api_masked_keys([key])) is masked, f"API {key}"


HEADER_LIST = "X-Real-IP $remote_addr;Authorization Bearer stored-bearer-token;X-Api-Key: stored-api-key;Access-Control-Allow-Headers Authorization"
FEED_URL = "https://feeds.example.com/a.txt?token=stored-query-token&format=txt https://user:stored-pass@feeds.example.com/b.txt"
DB_LIKE = "postgresql+psycopg://bw:stored-db-password@db.example.com:5432/bw?sslpassword=stored-ssl-pass"
VALUES = [
    ("REVERSE_PROXY_HEADERS", HEADER_LIST),
    ("REVERSE_PROXY_HEADERS_3", HEADER_LIST),
    (f"{SERVICE}_REVERSE_PROXY_HEADERS_1", HEADER_LIST),
    ("GRPC_HEADERS", HEADER_LIST),
    ("CUSTOM_HEADER", "Set-Cookie: session=stored-cookie"),
    ("BLACKLIST_IP_URLS", FEED_URL),
    (f"{SERVICE}_BLACKLIST_IP_URLS", FEED_URL),
    ("REVERSE_PROXY_HOST_1", "http://backend/api?api_key=stored-key&x=1"),
    ("PLUGIN_BANNER", DB_LIKE),
    ("LOG_LEVEL", "info"),
]


@pytest.mark.parametrize("key, value", VALUES, ids=[key for key, _ in VALUES])
def test_the_credentials_inside_a_value_are_masked_the_same_way(key, value, ui_mask, api_mask):
    """The two placeholders differ (`[REDACTED]` and `********`), the masked parts are the same."""
    ui = ui_mask({key: value})[key]
    api = api_mask({key: value})[key]

    assert ui.replace("[REDACTED]", "********") == api
    if key != "LOG_LEVEL":
        assert api != value
    for stored in (
        "stored-bearer-token",
        "stored-api-key",
        "stored-query-token",
        "stored-pass",
        "stored-cookie",
        "stored-key",
        "stored-db-password",
        "stored-ssl-pass",
    ):
        assert stored not in ui and stored not in api

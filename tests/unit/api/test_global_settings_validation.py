"""The global settings write path must validate before saving.

Follows the module-loader + stubbed-``sys.modules`` pattern established by
``test_api_upstreams.py``/``test_api_web_cache.py``: there is no live FastAPI
``TestClient`` in ``tests/unit/api``, so the router function is called directly against a
``Mock`` db.
"""

import importlib.util
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch

import pytest

from fixtures.api_utils import load_api_utils
from fixtures.api_utils_pure import add_pure_helpers
import schemas  # type: ignore
from Database import Database  # type: ignore

ROOT = Path(__file__).resolve().parents[3]


class _Router:
    def __init__(self, **_kwargs):
        pass

    def get(self, *_args, **_kwargs):
        return lambda function: function

    post = get
    put = get
    patch = get


class _Response:
    def __init__(self, *, status_code, content):
        self.status_code = status_code
        self.content = content


def _load_router():
    names = {
        "fastapi": ModuleType("fastapi"),
        "fastapi.responses": ModuleType("fastapi.responses"),
        "bw_global_settings": ModuleType("bw_global_settings"),
        "bw_global_settings.routers": ModuleType("bw_global_settings.routers"),
        "bw_global_settings.auth": ModuleType("bw_global_settings.auth"),
        "bw_global_settings.auth.guard": ModuleType("bw_global_settings.auth.guard"),
        "bw_global_settings.schemas": schemas,
        "bw_global_settings.utils": ModuleType("bw_global_settings.utils"),
    }
    names["fastapi"].APIRouter = _Router
    names["fastapi"].Depends = lambda dependency: dependency
    names["fastapi"].Request = SimpleNamespace
    names["fastapi"].Query = lambda default=..., **_kwargs: default
    names["fastapi.responses"].JSONResponse = _Response
    names["bw_global_settings"].__path__ = []
    names["bw_global_settings.routers"].__path__ = []
    names["bw_global_settings.auth"].__path__ = []
    names["bw_global_settings.auth.guard"].guard = object()
    names["bw_global_settings.utils"].get_db = Mock()
    names["bw_global_settings.utils"].LOGGER = Mock()
    # The REAL helper, not a Mock: it is pure, and the read endpoints' output is now its
    # output (dev fold-in row 45). See `fixtures/api_utils.py`.
    names["bw_global_settings.utils"].reportable_config = load_api_utils().reportable_config
    add_pure_helpers(names["bw_global_settings.utils"])
    # `http01.py` is loaded for real, not stubbed: it holds the shared refusal core both routers
    # now import, and a stub of it would make every assertion below assert the stub.
    http01_spec = importlib.util.spec_from_file_location("bw_global_settings.http01", ROOT / "src" / "api" / "app" / "http01.py")
    http01 = importlib.util.module_from_spec(http01_spec)
    http01_spec.loader.exec_module(http01)
    names["bw_global_settings.http01"] = http01
    with patch.dict(sys.modules, names):
        path = ROOT / "src" / "api" / "app" / "routers" / "global_settings.py"
        spec = importlib.util.spec_from_file_location("bw_global_settings.routers.global_settings", path)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module


ROUTER = _load_router()


def _request(*, admin=None, subject=None, credential=None):
    """What ``auth/guard.py`` leaves on ``request.state`` for each credential type."""
    state = SimpleNamespace()
    if admin is not None:
        state.auth_admin = admin
    if subject is not None:
        state.auth_subject = subject
    if credential is not None:
        state.auth_credential = credential
    return SimpleNamespace(state=state)


# `API_TOKEN` bearer: what autoconf, the UI and the wizard authenticate with. The guard records the credential type.
SHARED_BEARER = _request(admin=True, subject="api-token", credential="bearer")
# HTTP Basic admin: subject is the username.
BASIC_ADMIN = _request(admin=True, subject="alice", credential="basic")
# A Basic admin whose username is the bearer's subject label: Basic copies the username into `auth_subject`.
BASIC_NAMED_API_TOKEN = _request(admin=True, subject="api-token", credential="basic")
# Biscuit: biscuit.py never sets `auth_admin`, and sets `auth_subject` on /crowdsec paths only.
BISCUIT = _request(credential="biscuit")
BISCUIT_NAMED_API_TOKEN = _request(subject="api-token", credential="biscuit")
BISCUIT_FLAGGED_ADMIN_BY_MISTAKE = _request(admin="yes", subject="api-token", credential="biscuit")


@pytest.fixture
def db(monkeypatch):
    fake_db = Mock()
    # Empty by default: no pre-existing API-managed overrides to merge into the save.
    fake_db.get_non_default_settings.return_value = {}
    # The ownership gate must be exercised against the real compatibility rule, not a Mock
    # (a Mock return value is truthy, i.e. "always compatible", which would hide the gate).
    fake_db._methods_are_compatible = Database._methods_are_compatible
    # Same reason as above: a bare Mock is truthy, which the USE_TEMPLATE gate would read as
    # "every layer is unknown" and reject every save.
    fake_db.unknown_template_layers.return_value = []
    # The antibot gate reads the layers of a template a save names; a bare Mock is not a mapping.
    fake_db.get_template_settings.return_value = {}
    # ... and the declared defaults of the antibot settings, with no stored layer on top.
    fake_db.get_setting_defaults.return_value = {}
    # The declared-default fallback the http-01 gate reaches for when the snapshot carries no
    # global port row (`get_config` default-fills from `bw_settings.default`).
    fake_db.get_config.return_value = {"HTTP_PORT": "8080"}
    monkeypatch.setattr(ROUTER, "get_db", lambda: fake_db)
    return fake_db


def test_patch_rejects_a_value_the_setting_regex_forbids(db):
    db.is_valid_setting.return_value = (False, "not matching regex: '^(no|cookie|captcha)$'")

    response = ROUTER.update_global_settings(schemas.GlobalSettingsUpdate({"USE_ANTIBOT": "yes"}))

    assert response.status_code == 400
    assert "USE_ANTIBOT" in response.content["message"]
    db.save_config.assert_not_called()


def test_patch_accepts_a_legal_value(db):
    db.is_valid_setting.return_value = (True, "")
    db.save_config.return_value = set()

    response = ROUTER.update_global_settings(schemas.GlobalSettingsUpdate({"USE_ANTIBOT": "captcha"}))

    assert response.status_code == 200
    db.save_config.assert_called_once()


def test_a_legacy_invalid_value_on_an_untouched_key_does_not_block_the_save(db):
    """Validation applies to keys in THIS payload, not to pre-existing rows."""

    # A previously-stored, now-illegal value on a key absent from this payload.
    db.get_non_default_settings.return_value = {
        "OLD_BAD_SETTING": {"value": "not-legal-anymore", "method": "api"},
    }

    def validate(setting, **_kwargs):
        return (False, "legacy") if setting == "OLD_BAD_SETTING" else (True, "")

    db.is_valid_setting.side_effect = validate
    db.save_config.return_value = set()

    response = ROUTER.update_global_settings(schemas.GlobalSettingsUpdate({"USE_ANTIBOT": "captcha"}))

    assert response.status_code == 200
    db.save_config.assert_called_once()
    # is_valid_setting must never have been asked about the untouched legacy key.
    validated_keys = {call.args[0] for call in db.is_valid_setting.call_args_list}
    assert "OLD_BAD_SETTING" not in validated_keys


# --- ownership gate ---------------------------------------------------------------
# save_config silently skips a row whose method 'api' may not take over, so without this
# gate the endpoint answered 200 "success" having written nothing at all.


@pytest.fixture
def writable_db(db):
    """A db that accepts every value and every save — leaves ownership as the only variable."""
    db.is_valid_setting.return_value = (True, "")
    db.save_config.return_value = set()
    return db


@pytest.mark.parametrize("owner", ("scheduler", "autoconf"))
def test_patch_refuses_a_key_owned_by_a_method_api_cannot_overwrite(writable_db, owner):
    writable_db.get_non_default_settings.return_value = {"USE_ANTIBOT": {"value": "no", "method": owner}}

    response = ROUTER.update_global_settings(schemas.GlobalSettingsUpdate({"USE_ANTIBOT": "captcha"}))

    assert response.status_code == 409
    assert "USE_ANTIBOT" in response.content["message"]
    assert owner in response.content["message"]
    writable_db.save_config.assert_not_called()


@pytest.mark.parametrize("owner", ("ui", "api"))
def test_patch_overwrites_a_key_owned_by_an_interchangeable_method(writable_db, owner):
    """ui and api are interchangeable per Database._methods_are_compatible."""

    writable_db.get_non_default_settings.return_value = {"USE_ANTIBOT": {"value": "no", "method": owner}}

    response = ROUTER.update_global_settings(schemas.GlobalSettingsUpdate({"USE_ANTIBOT": "captcha"}))

    assert response.status_code == 200
    writable_db.save_config.assert_called_once()


def test_patch_accepts_a_key_that_has_no_row_yet(writable_db):
    """No entry means no Global_values row, so save_config INSERTs it whatever the method."""

    writable_db.get_non_default_settings.return_value = {"SOMETHING_ELSE": {"value": "x", "method": "scheduler"}}

    response = ROUTER.update_global_settings(schemas.GlobalSettingsUpdate({"USE_ANTIBOT": "captcha"}))

    assert response.status_code == 200
    writable_db.save_config.assert_called_once()


def test_patch_refuses_the_whole_payload_when_one_key_is_owned_elsewhere(writable_db):
    """All-or-nothing: a partial silent apply is the defect this gate fixes."""

    writable_db.get_non_default_settings.return_value = {
        "USE_ANTIBOT": {"value": "no", "method": "scheduler"},
        "USE_REVERSE_PROXY": {"value": "no", "method": "api"},
    }

    response = ROUTER.update_global_settings(schemas.GlobalSettingsUpdate({"USE_REVERSE_PROXY": "yes", "USE_ANTIBOT": "captcha"}))

    assert response.status_code == 409
    assert "USE_ANTIBOT (scheduler)" in response.content["message"]
    assert "USE_REVERSE_PROXY" not in response.content["message"]
    writable_db.save_config.assert_not_called()


def test_patch_of_a_foreign_owned_key_already_at_the_requested_value_is_not_a_conflict(writable_db):
    """Ownership alone is not a refused write — save_config gates its refusal on `value_changed`.

    If the row already holds what the caller is asking for, nothing was going to be written and
    nothing was silently dropped, so the 200 is truthful. Conflicting on ownership alone broke the
    canonical merge-PATCH flow (GET the config, edit one key, PATCH the whole dict back), which in
    Docker/compose carries a scheduler-owned value for nearly every non-default global.
    """

    writable_db.get_non_default_settings.return_value = {"LOG_LEVEL": {"value": "info", "method": "scheduler"}}

    response = ROUTER.update_global_settings(schemas.GlobalSettingsUpdate({"LOG_LEVEL": "info"}))

    assert response.status_code == 200
    writable_db.save_config.assert_called_once()


def test_patch_refuses_a_suffix_zero_key_whose_row_is_keyed_plainly(writable_db):
    """`FOO_0` must resolve to the plainly-keyed row, or it slips the gate and gets a false 200.

    get_non_default_settings appends the suffix only when the setting is `multiple` AND the suffix
    is > 0, so a suffix-0 row comes back as `WHITELIST_URL`. save_config's SUFFIX_RX resolves the
    payload key `WHITELIST_URL_0` to that same row and then drops the write.
    """

    writable_db.get_non_default_settings.return_value = {"WHITELIST_URL": {"value": "http://a", "method": "scheduler"}}

    response = ROUTER.update_global_settings(schemas.GlobalSettingsUpdate({"WHITELIST_URL_0": "http://b"}))

    assert response.status_code == 409
    assert "WHITELIST_URL_0 (scheduler)" in response.content["message"]
    writable_db.save_config.assert_not_called()


def test_patch_does_not_mistake_a_double_digit_suffix_for_suffix_zero(writable_db):
    """`FOO_10` ends in a '0' but is keyed with its suffix, so it must not be truncated to `FOO_1`."""

    writable_db.get_non_default_settings.return_value = {"WHITELIST_URL_10": {"value": "http://a", "method": "scheduler"}}

    response = ROUTER.update_global_settings(schemas.GlobalSettingsUpdate({"WHITELIST_URL_10": "http://b"}))

    assert response.status_code == 409
    assert "WHITELIST_URL_10 (scheduler)" in response.content["message"]


def test_patch_does_not_let_the_synthetic_server_name_method_trigger_a_conflict(writable_db):
    """get_non_default_settings always reports SERVER_NAME as method='scheduler' (it overwrites
    the entry with the service list), so the gate must skip it or every payload carrying
    SERVER_NAME would 409 on a method that is not the row's real owner."""

    writable_db.get_non_default_settings.return_value = {"SERVER_NAME": {"value": "app.example.com", "method": "scheduler"}}

    response = ROUTER.update_global_settings(schemas.GlobalSettingsUpdate({"SERVER_NAME": "app.example.com other.example.com"}))

    assert response.status_code == 200
    writable_db.save_config.assert_called_once()


# --- the USE_TEMPLATE referential gate --------------------------------------------


def test_patch_rejects_an_unknown_global_template_layer(db):
    """A global USE_TEMPLATE is the fallback for every service without its own, so a typo here
    drops a layer fleet-wide. Its regex is `^.*$`, so only a referential check can catch it."""
    db.is_valid_setting.return_value = (True, "")
    db.unknown_template_layers.return_value = [(2, "typo")]

    response = ROUTER.update_global_settings(schemas.GlobalSettingsUpdate({"USE_TEMPLATE": "low typo"}))

    assert response.status_code == 400
    assert "USE_TEMPLATE" in response.content["message"]
    assert "position 2" in response.content["message"]
    db.save_config.assert_not_called()


def test_patch_accepts_a_fully_known_global_template_list(db):
    db.is_valid_setting.return_value = (True, "")
    db.unknown_template_layers.return_value = []
    db.save_config.return_value = set()

    response = ROUTER.update_global_settings(schemas.GlobalSettingsUpdate({"USE_TEMPLATE": "low high"}))

    assert response.status_code == 200
    db.save_config.assert_called_once()


def test_the_layer_check_runs_only_for_use_template(db):
    db.is_valid_setting.return_value = (True, "")
    db.save_config.return_value = set()

    ROUTER.update_global_settings(schemas.GlobalSettingsUpdate({"USE_ANTIBOT": "captcha"}))

    db.unknown_template_layers.assert_not_called()


# --- the fleet-wide HTTP-01 gate --------------------------------------------------


class TestAGlobalHttp01WriteMayNotStrandAService:
    """``POST``/``PATCH /services`` has refused this per service since ``HTTP_PORT`` became
    multisite, but the two paths that write the same settings FLEET-WIDE did not: a global
    ``LETS_ENCRYPT_CHALLENGE=http`` reached a service that had been moved off the fleet's HTTP
    listener and failed sixty seconds later inside the certificate job, against a rate-limited
    ACME account, with nobody watching.

    A global write differs from a single-service one in what it must report: it can strand many
    services at once, so every offending one is named -- being told about the first of five means
    fixing it and being refused again four times.
    """

    MOVED = "moved.example.com"
    ALIGNED = "aligned.example.com"

    def _snapshot(self, **extra):
        """A fleet on 8080 with one service that declared a port of its own."""
        config = {
            "SERVER_NAME": f"{self.ALIGNED} {self.MOVED}",
            "MULTISITE": "yes",
            "HTTP_PORT": "8080",
            f"{self.MOVED}_HTTP_PORT": "9080",
        }
        config.update(extra)
        return config

    def _wire(self, db, snapshot, rows=None):
        """``_current_api_global_overrides`` and the http-01 gate both call
        ``get_non_default_settings``; only the first asks for ``methods``."""

        def get_non_default_settings(**kwargs):
            return dict(rows or {}) if kwargs.get("methods") else dict(snapshot)

        db.get_non_default_settings.side_effect = get_non_default_settings

    def test_turning_on_the_http_challenge_globally_is_refused(self, writable_db):
        self._wire(writable_db, self._snapshot(AUTO_LETS_ENCRYPT="yes"))

        response = ROUTER.update_global_settings(schemas.GlobalSettingsUpdate({"LETS_ENCRYPT_CHALLENGE": "http"}))

        assert response.status_code == 400
        message = response.content["message"]
        assert self.MOVED in message, message
        assert "9080" in message and "8080" in message, message
        assert "LETS_ENCRYPT_CHALLENGE=dns" in message, message
        writable_db.save_config.assert_not_called()

    def test_turning_on_lets_encrypt_globally_is_refused_too(self, writable_db):
        """``LETS_ENCRYPT_CHALLENGE`` defaults to ``http``, so ``AUTO_LETS_ENCRYPT=yes`` alone
        arms the challenge -- the payload never has to mention it."""
        self._wire(writable_db, self._snapshot())

        response = ROUTER.update_global_settings(schemas.GlobalSettingsUpdate({"AUTO_LETS_ENCRYPT": "yes"}))

        assert response.status_code == 400
        assert self.MOVED in response.content["message"]
        writable_db.save_config.assert_not_called()

    def test_a_clean_fleet_still_passes(self, writable_db):
        """Anti-vacuity, and the contract for every existing deployment: no service moved, so the
        same write goes through exactly as before the gate existed."""
        snapshot = self._snapshot()
        del snapshot[f"{self.MOVED}_HTTP_PORT"]
        self._wire(writable_db, snapshot)

        response = ROUTER.update_global_settings(schemas.GlobalSettingsUpdate({"AUTO_LETS_ENCRYPT": "yes", "LETS_ENCRYPT_CHALLENGE": "http"}))

        assert response.status_code == 200
        writable_db.save_config.assert_called_once()

    def test_every_stranded_service_is_named(self, writable_db):
        second = "other.example.com"
        snapshot = self._snapshot(AUTO_LETS_ENCRYPT="yes")
        snapshot["SERVER_NAME"] = f"{self.ALIGNED} {self.MOVED} {second}"
        snapshot[f"{second}_HTTP_PORT"] = "9081"
        self._wire(writable_db, snapshot)

        response = ROUTER.update_global_settings(schemas.GlobalSettingsUpdate({"LETS_ENCRYPT_CHALLENGE": "http"}))

        assert response.status_code == 400
        message = response.content["message"]
        assert self.MOVED in message and second in message, message
        assert self.ALIGNED not in message, message

    def test_moving_the_fleet_port_strands_a_service_that_spelled_out_the_old_one(self, writable_db):
        """The other direction, and the reason ``HTTP_PORT`` is in the trigger set: the service
        did not move, the fleet did -- and the service now differs from it just the same."""
        self._wire(writable_db, self._snapshot(AUTO_LETS_ENCRYPT="yes", **{f"{self.MOVED}_HTTP_PORT": "8080"}))

        response = ROUTER.update_global_settings(schemas.GlobalSettingsUpdate({"HTTP_PORT": "9080"}))

        assert response.status_code == 400
        assert self.MOVED in response.content["message"]
        writable_db.save_config.assert_not_called()

    def test_a_service_using_the_dns_challenge_is_left_alone(self, writable_db):
        self._wire(writable_db, self._snapshot(AUTO_LETS_ENCRYPT="yes", **{f"{self.MOVED}_LETS_ENCRYPT_CHALLENGE": "dns"}))

        response = ROUTER.update_global_settings(schemas.GlobalSettingsUpdate({"LETS_ENCRYPT_CHALLENGE": "http"}))

        assert response.status_code == 200
        writable_db.save_config.assert_called_once()

    def test_a_stock_fleet_can_still_turn_lets_encrypt_on(self, writable_db):
        """No global ``HTTP_PORT`` row (nobody moved it) and no service override either -- the
        commonest fleet there is, and the one this endpoint's whole purpose is to serve.

        The declared-default recovery used to be added to the GLOBAL side of the comparison only,
        so every service's empty port list read as moved off ``['8080']`` and a plain
        ``AUTO_LETS_ENCRYPT=yes`` was refused fleet-wide with "it listens on its own HTTP port(s)
        (none)". The default now reaches both sides."""
        self._wire(writable_db, {"SERVER_NAME": f"{self.ALIGNED} {self.MOVED}", "MULTISITE": "yes"})

        response = ROUTER.update_global_settings(schemas.GlobalSettingsUpdate({"AUTO_LETS_ENCRYPT": "yes"}))

        assert response.status_code == 200, response.content
        writable_db.save_config.assert_called_once()

    def test_an_unrelated_payload_reads_no_snapshot(self, writable_db):
        """The gate is the one check here that is not payload-only, so it has to stay off the
        common path: a payload that cannot change the answer must not pay a full config read.
        ``_current_api_global_overrides`` is the only other caller, hence exactly one call."""
        self._wire(writable_db, self._snapshot(AUTO_LETS_ENCRYPT="yes"))

        response = ROUTER.update_global_settings(schemas.GlobalSettingsUpdate({"USE_ANTIBOT": "captcha"}))

        assert response.status_code == 200
        assert writable_db.get_non_default_settings.call_count == 1


class TestTheConfigPutIsGatedTheSameWay:
    """``PUT /global_settings/config`` is the autoconf settings-apply path
    (``autoconf/Config.py:apply`` -> ``AutoconfApiClient.save_config``) and the UI's config
    editor. Its payload is the COMPLETE desired state, so unlike the PATCH above there is nothing
    to merge -- but it wrote the same stranding combination with no check at all.

    Detection is asserted here through an INTERACTIVE caller, where the answer is a refusal. What
    the two callers then do with that answer is ``TestTheAutoconfCallerIsWarnedNotRefused``.
    """

    MOVED = "moved.example.com"

    def _config(self, **extra):
        config = {
            "SERVER_NAME": self.MOVED,
            "MULTISITE": "yes",
            "HTTP_PORT": "8080",
            f"{self.MOVED}_HTTP_PORT": "9080",
            "AUTO_LETS_ENCRYPT": "yes",
        }
        config.update(extra)
        return config

    def _put(self, config, method="ui"):
        return ROUTER.save_config(schemas.SaveConfigRequest(config=config, method=method), SHARED_BEARER)

    def test_a_config_that_strands_a_service(self, writable_db):
        response = self._put(self._config())

        assert response.status_code == 400
        message = response.content["message"]
        assert self.MOVED in message and "9080" in message, message
        writable_db.save_config.assert_not_called()

    def test_a_config_that_strands_nothing_is_saved(self, writable_db):
        config = self._config()
        del config[f"{self.MOVED}_HTTP_PORT"]

        response = self._put(config)

        assert response.status_code == 200
        writable_db.save_config.assert_called_once()

    def test_a_config_shaped_the_way_autoconf_builds_one(self, writable_db):
        """The real autoconf PAYLOAD shape, which is orthogonal to the caller.
        ``Config.__get_full_env`` emits ``SERVER_NAME``, ``MULTISITE`` and one PREFIXED key per
        container label -- there is no global ``AUTO_LETS_ENCRYPT`` and no global ``HTTP_PORT``
        row at all, so a trigger that only looked at unprefixed keys would wave through exactly
        the shape this gate was added for. The fleet's port comes from the declared default
        instead (``get_config``)."""
        response = self._put(self._autoconf_shaped())

        assert response.status_code == 400, response.content
        assert self.MOVED in response.content["message"]
        writable_db.save_config.assert_not_called()

    def test_a_prefixed_port_list_repetition_still_triggers_the_check(self, writable_db):
        """``<service>_HTTP_PORT_1`` -- a prefix AND a numeric suffix on the same key."""
        config = self._autoconf_shaped()
        del config[f"{self.MOVED}_HTTP_PORT"]
        config[f"{self.MOVED}_HTTP_PORT_1"] = "9081"

        response = self._put(config)

        assert response.status_code == 400, response.content
        assert "9081" in response.content["message"]

    def test_a_config_with_no_lets_encrypt_at_all_is_saved(self, writable_db):
        """The moved service is still there; nothing asks it to answer a challenge."""
        config = self._config()
        del config["AUTO_LETS_ENCRYPT"]

        response = self._put(config)

        assert response.status_code == 200
        writable_db.save_config.assert_called_once()

    def _autoconf_shaped(self):
        return {
            "SERVER_NAME": self.MOVED,
            "MULTISITE": "yes",
            f"{self.MOVED}_HTTP_PORT": "9080",
            f"{self.MOVED}_AUTO_LETS_ENCRYPT": "yes",
        }


class TestTheAutoconfCallerIsWarnedNotRefused(TestTheConfigPutIsGatedTheSameWay):
    """The one place the answer is not a refusal.

    ``autoconf`` is a declarative reconciler with no operator in the loop, and its payload is the
    WHOLE fleet: refusing it leaves every OTHER service unconfigured too -- on a first boot,
    nothing at all -- because one container carries a bad label. That trades one service's
    certificate failure for a fleet-wide outage, which is worse than the defect being fixed. So
    the same message is logged and the configuration is saved unchanged: the offending service's
    order fails exactly as it does today, no worse, and the operator gets the diagnostic at apply
    time instead of sixty seconds later inside a job.

    Inherits the class above so every detection case is re-run through the autoconf caller too --
    the shapes must be recognised identically; only the response differs.
    """

    @pytest.fixture(autouse=True)
    def logger(self, monkeypatch):
        fake = Mock()
        monkeypatch.setattr(ROUTER, "LOGGER", fake)
        return fake

    def _put(self, config, method="autoconf"):
        return ROUTER.save_config(schemas.SaveConfigRequest(config=config, method=method), SHARED_BEARER)

    def test_a_config_that_strands_a_service(self, writable_db, logger):
        """Same payload as the parent, opposite outcome: saved, and loudly."""
        response = self._put(self._config())

        assert response.status_code == 200, response.content
        writable_db.save_config.assert_called_once()
        logged = " ".join(str(call) for call in logger.error.call_args_list)
        assert self.MOVED in logged and "9080" in logged, logged
        assert "LETS_ENCRYPT_CHALLENGE=dns" in logged, logged

    def test_a_config_shaped_the_way_autoconf_builds_one(self, writable_db, logger):
        response = self._put(self._autoconf_shaped())

        assert response.status_code == 200, response.content
        writable_db.save_config.assert_called_once()
        assert self.MOVED in " ".join(str(call) for call in logger.error.call_args_list)

    def test_a_prefixed_port_list_repetition_still_triggers_the_check(self, writable_db, logger):
        config = self._autoconf_shaped()
        del config[f"{self.MOVED}_HTTP_PORT"]
        config[f"{self.MOVED}_HTTP_PORT_1"] = "9081"

        response = self._put(config)

        assert response.status_code == 200, response.content
        writable_db.save_config.assert_called_once()
        assert "9081" in " ".join(str(call) for call in logger.error.call_args_list)

    def test_the_config_is_saved_exactly_as_it_arrived(self, writable_db, logger):
        """Warn, never repair. A reconciler that quietly moved the port back or switched the
        challenge would be deciding what the operator meant."""
        config = self._autoconf_shaped()

        self._put(dict(config))

        saved = writable_db.save_config.call_args[0][0]
        assert saved == config, saved

    def test_a_clean_autoconf_config_logs_nothing(self, writable_db, logger):
        """Anti-vacuity for the log assertions above: the ERROR is not emitted unconditionally."""
        config = self._autoconf_shaped()
        del config[f"{self.MOVED}_HTTP_PORT"]

        response = self._put(config)

        assert response.status_code == 200
        writable_db.save_config.assert_called_once()
        logger.error.assert_not_called()


class TestSettingDraftsTravelThroughThePut:
    """The UI has no database access in 1.7, so the RAW editor's draft map reaches
    ``save_config`` only through ``PUT /global_settings/config``. Additive: a caller that sends
    no map -- autoconf, every older client -- saves exactly as before."""

    def _put(self, **kwargs):
        return ROUTER.save_config(schemas.SaveConfigRequest(config={"MULTISITE": "no", "USE_GZIP": "yes"}, method="ui", **kwargs), SHARED_BEARER)

    def test_the_draft_map_reaches_save_config(self, writable_db):
        response = self._put(draft_settings={"USE_GZIP": True, "USE_CORS": None, "USE_BROTLI": False})

        assert response.status_code == 200, response.content
        assert writable_db.save_config.call_args.kwargs["draft_settings"] == {"USE_GZIP": True, "USE_CORS": None, "USE_BROTLI": False}

    def test_no_map_means_no_draft_changes(self, writable_db):
        self._put()

        assert writable_db.save_config.call_args.kwargs["draft_settings"] is None

    @pytest.mark.parametrize("state", ("yes", "no", 1, "true"))
    def test_a_state_that_is_not_a_boolean_or_null_is_refused(self, state):
        with pytest.raises(ValueError):
            schemas.SaveConfigRequest(config={}, method="ui", draft_settings={"USE_GZIP": state})


class TestThePutRefusesAnUnknownTemplateWhateverMethodTheBodyNames:
    """``method`` is a field of the request body, so a check keyed on it is a check the caller
    chooses. ``Database.save_config`` refuses an unknown template only for ``ui``/``api``; the route
    refuses it for every method except ``autoconf`` (which reads the environment, where a template
    an external plugin ships is named before the plugin is installed)."""

    # every value `schemas.SaveConfigRequest` lets a body carry, minus the exempt one
    REFUSED = ("ui", "api", "wizard", "manual", "scheduler")

    @pytest.fixture(autouse=True)
    def _template_catalog(self, writable_db):
        # `ghost` does not exist; everything else does.
        writable_db.unknown_template_layers.side_effect = lambda value: [(i, layer) for i, layer in enumerate(value.split(), start=1) if layer == "ghost"]
        return writable_db

    def _put(self, config, method):
        return ROUTER.save_config(schemas.SaveConfigRequest(config=config, method=method), SHARED_BEARER)

    @pytest.mark.parametrize("method", REFUSED)
    def test_the_reviewers_probe_is_refused_and_stores_nothing(self, writable_db, method):
        response = self._put({"USE_TEMPLATE": "low ghost"}, method)

        assert response.status_code == 400, response.content
        assert 'USE_TEMPLATE: unknown template "ghost" at position 2' in response.content["message"]
        writable_db.save_config.assert_not_called()

    @pytest.mark.parametrize("method", REFUSED)
    def test_a_service_level_unknown_template_is_refused_too(self, writable_db, method):
        response = self._put({"SERVER_NAME": "a.example.com", "a.example.com_USE_TEMPLATE": "ghost"}, method)

        assert response.status_code == 400, response.content
        assert "a.example.com_USE_TEMPLATE" in response.content["message"]
        writable_db.save_config.assert_not_called()

    @pytest.mark.parametrize("method", ("download", "bogus"))
    def test_a_method_the_schema_does_not_allow_never_reaches_the_route(self, method):
        with pytest.raises(ValueError):
            schemas.SaveConfigRequest(config={"USE_TEMPLATE": "ghost"}, method=method)

    @pytest.mark.parametrize("method", REFUSED)
    def test_a_known_template_is_saved(self, writable_db, method):
        response = self._put({"USE_TEMPLATE": "low high"}, method)

        assert response.status_code == 200, response.content
        writable_db.save_config.assert_called_once()

    def test_autoconf_stays_exempt(self, writable_db):
        """The shared bearer is what autoconf authenticates with. Other credentials: ``TestTheAutoconfExceptionsBelongToTheSharedBearer``."""
        response = self._put({"USE_TEMPLATE": "ghost"}, "autoconf")

        assert response.status_code == 200, response.content
        writable_db.save_config.assert_called_once()

    @pytest.mark.parametrize("method", REFUSED)
    def test_a_stored_unknown_template_does_not_refuse_a_round_trip(self, writable_db, method):
        """The payload is the whole desired state: an unchanged value is not this save's doing."""
        writable_db.get_non_default_settings.return_value = {"USE_TEMPLATE": "ghost"}

        response = self._put({"USE_TEMPLATE": "ghost", "USE_GZIP": "yes"}, method)

        assert response.status_code == 200, response.content
        writable_db.save_config.assert_called_once()

    def test_a_payload_without_a_template_key_pays_no_read(self, writable_db):
        response = self._put({"USE_GZIP": "yes"}, "manual")

        assert response.status_code == 200
        writable_db.get_non_default_settings.assert_not_called()
        writable_db.unknown_template_layers.assert_not_called()


class TestTheAutoconfExceptionsBelongToTheSharedBearer:
    """``method`` is a body field. The two autoconf exceptions (http-01 stranding, unknown template)
    exist because autoconf authenticates with the shared ``API_TOKEN`` bearer and must not be refused
    on a first boot. A delegated credential (Biscuit) is narrower than that token by design, so it
    gets both checks whatever ``method`` it names; so does a Basic admin (the code can tell it from
    the bearer by ``auth_subject``)."""

    DELEGATED = {
        "basic-admin": BASIC_ADMIN,
        "basic-admin-named-api-token": BASIC_NAMED_API_TOKEN,
        "biscuit": BISCUIT,
        "biscuit-subject-api-token": BISCUIT_NAMED_API_TOKEN,
        "biscuit-truthy-admin": BISCUIT_FLAGGED_ADMIN_BY_MISTAKE,
    }
    MOVED = "moved.example.com"

    @pytest.fixture(autouse=True)
    def _catalog(self, writable_db):
        writable_db.unknown_template_layers.side_effect = lambda value: [(i, layer) for i, layer in enumerate(value.split(), start=1) if layer == "ghost"]
        return writable_db

    @pytest.fixture(autouse=True)
    def logger(self, monkeypatch):
        fake = Mock()
        monkeypatch.setattr(ROUTER, "LOGGER", fake)
        return fake

    def _put(self, request, config, method="autoconf"):
        return ROUTER.save_config(schemas.SaveConfigRequest(config=config, method=method), request)

    def _stranding(self):
        return {"SERVER_NAME": self.MOVED, "MULTISITE": "yes", "HTTP_PORT": "8080", f"{self.MOVED}_HTTP_PORT": "9080", "AUTO_LETS_ENCRYPT": "yes"}

    @pytest.mark.parametrize("who", DELEGATED)
    def test_a_delegated_caller_naming_autoconf_gets_the_template_refusal(self, writable_db, who):
        response = self._put(self.DELEGATED[who], {"USE_TEMPLATE": "low ghost"})

        assert response.status_code == 400, response.content
        assert 'USE_TEMPLATE: unknown template "ghost" at position 2' in response.content["message"]
        writable_db.save_config.assert_not_called()

    @pytest.mark.parametrize("who", DELEGATED)
    def test_a_delegated_caller_naming_autoconf_gets_the_http01_refusal(self, writable_db, logger, who):
        response = self._put(self.DELEGATED[who], self._stranding())

        assert response.status_code == 400, response.content
        assert self.MOVED in response.content["message"] and "9080" in response.content["message"]
        writable_db.save_config.assert_not_called()
        logger.error.assert_not_called()

    def test_the_shared_bearer_naming_autoconf_still_saves_both(self, writable_db, logger):
        template = self._put(SHARED_BEARER, {"USE_TEMPLATE": "ghost"})
        stranding = self._put(SHARED_BEARER, self._stranding())

        assert template.status_code == 200, template.content
        assert stranding.status_code == 200, stranding.content
        assert writable_db.save_config.call_count == 2
        assert self.MOVED in " ".join(str(call) for call in logger.error.call_args_list)

    @pytest.mark.parametrize("who", ("shared-bearer", "basic-admin", "biscuit"))
    @pytest.mark.parametrize("method", ("ui", "wizard", "manual", "scheduler"))
    def test_every_other_method_is_checked_for_every_caller(self, writable_db, who, method):
        request = {"shared-bearer": SHARED_BEARER, **self.DELEGATED}[who]

        assert self._put(request, {"USE_TEMPLATE": "ghost"}, method).status_code == 400
        assert self._put(request, self._stranding(), method).status_code == 400
        writable_db.save_config.assert_not_called()

    @pytest.mark.parametrize("who", DELEGATED)
    def test_a_delegated_caller_with_a_clean_autoconf_payload_is_saved(self, writable_db, who):
        response = self._put(self.DELEGATED[who], {"USE_TEMPLATE": "low"})

        assert response.status_code == 200, response.content
        writable_db.save_config.assert_called_once()


class TestTheSaveRepeatsTheTemplateCheckUnderItsLock:
    """The route's pre-save read is outside the write transaction. Whenever the route's own template
    check applies it passes ``refuse_unknown_templates=True``, so ``Database.save_config`` repeats the
    check under the location lock. Needs the keyword to exist on the real method (lane FIX-LOCK-3)."""

    def _put(self, request, method, config=None):
        return ROUTER.save_config(schemas.SaveConfigRequest(config=config or {"USE_GZIP": "yes"}, method=method), request)

    @pytest.mark.parametrize("method", ("ui", "wizard", "manual", "scheduler"))
    def test_the_keyword_is_true_for_every_checked_method(self, writable_db, method):
        self._put(SHARED_BEARER, method)

        assert writable_db.save_config.call_args.kwargs["refuse_unknown_templates"] is True

    @pytest.mark.parametrize("request_", (BASIC_ADMIN, BISCUIT))
    def test_the_keyword_is_true_for_a_delegated_autoconf_caller(self, writable_db, request_):
        self._put(request_, "autoconf")

        assert writable_db.save_config.call_args.kwargs["refuse_unknown_templates"] is True

    def test_the_keyword_is_left_unset_for_the_shared_bearer_naming_autoconf(self, writable_db):
        self._put(SHARED_BEARER, "autoconf")

        assert "refuse_unknown_templates" not in writable_db.save_config.call_args.kwargs

    def test_the_databases_refusal_under_the_lock_is_the_same_400(self, writable_db):
        message = 'Invalid setting USE_TEMPLATE: unknown template "ghost" at position 1'
        writable_db.save_config.return_value = message

        response = self._put(SHARED_BEARER, "manual", {"USE_TEMPLATE": "low"})

        assert response.status_code == 400, response.content
        assert response.content["message"] == message

    def test_any_other_database_error_stays_a_500(self, writable_db):
        writable_db.save_config.return_value = "boom"

        assert self._put(SHARED_BEARER, "manual").status_code == 500

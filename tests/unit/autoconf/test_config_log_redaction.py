"""Secret settings and arbitrary custom-config bodies never reach autoconf logs."""

import json
import logging
from copy import deepcopy
from pathlib import Path

import pytest
from _port_helpers import K8S, bare_controller
from test_config import Config, _Api, _Capture

SECRET = "autoconf-canary-do-not-log"
HOST = "app.example"
ROOT = Path(__file__).resolve().parents[3]
PASSWORD_KEYS = sorted(
    {
        key
        for path in [ROOT / "src/common/settings.json", *sorted((ROOT / "src/common/core").glob("*/plugin.json"))]
        for key, setting in (lambda data: data.get("settings", data))(json.loads(path.read_text())).items()
        if isinstance(setting, dict) and setting.get("type") == "password"
    }
)
SECRET_KEYS = sorted(set(PASSWORD_KEYS) | {"AUTH_BASIC_USER", "DATABASE_URI", "CUSTOM_SSL_KEY_DATA", "DNS_CREDENTIAL_ITEM", "PRO_LICENSE_KEY", "HEADER_VALUE"})


@pytest.fixture
def captured_config():
    api = _Api()
    cfg = Config("docker", api_client=api)
    capture = _Capture()
    logger = cfg._Config__logger
    level = logger.level
    logger.setLevel(logging.DEBUG)
    logger.addHandler(capture)
    try:
        yield cfg, api, capture
    finally:
        logger.removeHandler(capture)
        logger.setLevel(level)


@pytest.mark.parametrize("branch", ["instances", "services", "configs", "extra_config"])
def test_changed_and_saved_values_are_redacted(captured_config, branch):
    cfg, api, capture = captured_config
    instances = [{"hostname": "bw", "env": {"API_TOKEN": SECRET}}]
    services = [{"SERVER_NAME": HOST, "CUSTOM_SSL_KEY_DATA": SECRET, "USE_ANTIBOT": "captcha"}]
    configs = {"http": {"site.conf": SECRET.encode()}}
    extra = {"REDIS_PASSWORD": SECRET}
    assert cfg.apply(instances, services, configs=configs, extra_config=extra, first=True)
    changed = deepcopy([instances, services, configs, extra])
    if branch == "instances":
        changed[0][0]["env"]["API_TOKEN"] += "-new"
    elif branch == "services":
        changed[1][0]["CUSTOM_SSL_KEY_DATA"] += "-new"
    elif branch == "configs":
        changed[2]["http"]["site.conf"] += b"-new"
    else:
        changed[3]["REDIS_PASSWORD"] += "-new"
    assert cfg.update_needed(*changed)
    text = " ".join(record.getMessage() for record in capture.records)
    assert f"{branch.replace('_', ' ').capitalize()} changed:" in text
    assert "Saving config via API" in text
    assert SECRET not in text
    # Redaction must never alter data sent to the API.
    assert api.update_instances.call_args.args[0] == instances
    assert api.save_config.call_args.args[0][f"{HOST}_CUSTOM_SSL_KEY_DATA"] == SECRET
    assert api.save_custom_configs.call_args.args[0][0]["value"] == SECRET


def test_rejected_setting_value_is_not_logged(captured_config):
    cfg, api, capture = captured_config
    api.validate_setting = lambda key, **kwargs: (key == "SERVER_NAME", "invalid setting")
    assert cfg.apply([], [{"SERVER_NAME": HOST, "NOT_A_SETTING": SECRET}])
    text = " ".join(record.getMessage() for record in capture.records)
    assert "Variable NOT_A_SETTING" in text
    assert SECRET not in text


@pytest.mark.parametrize("key", SECRET_KEYS)
def test_all_secret_settings_hide_nested_and_validation_values(captured_config, key):
    cfg, api, capture = captured_config
    api.validate_setting = lambda name, **kwargs: (name == "SERVER_NAME", f"invalid value {SECRET}")
    assert cfg.apply([], [{"SERVER_NAME": HOST, key: SECRET}])
    text = " ".join(record.getMessage() for record in capture.records)
    assert f"Variable {key}" in text
    assert SECRET not in text
    nested = {"env": [{f"{HOST}_{key}_2": SECRET}], key.lower(): (SECRET,)}
    assert SECRET not in str(cfg._redact_secrets(nested))
    assert nested["env"][0][f"{HOST}_{key}_2"] == SECRET


@pytest.mark.parametrize("key", SECRET_KEYS)
@pytest.mark.parametrize("level", [logging.DEBUG, logging.INFO, logging.WARNING, logging.ERROR, logging.CRITICAL])
def test_kubernetes_conflicts_never_log_secrets(key, level):
    ctrl = bare_controller()
    ctrl._settings = {}
    ctrl._logger = logging.getLogger("autoconf-conflict-test")
    capture = _Capture()
    ctrl._logger.setLevel(level)
    ctrl._logger.addHandler(capture)
    try:
        services = [{"SERVER_NAME": HOST, "NAMESPACE": "default", key: SECRET + suffix} for suffix in ("-old", "-new")]
        merged = ctrl._merge_services_by_server_name(services)
        assert merged[0][key] == SECRET + "-new"
        assert SECRET not in " ".join(record.getMessage() for record in capture.records)
        for variant in (key, f"{HOST}_{key}_2"):
            assert ctrl._format_conflict_value(variant, SECRET) == "'<redacted>'"
        assert ctrl._format_conflict_value("USE_ANTIBOT", "captcha") == "'captcha'"
    finally:
        ctrl._logger.removeHandler(capture)


def test_password_setting_inventory_is_not_empty():
    assert "REDIS_PASSWORD" in PASSWORD_KEYS
    assert K8S.KubernetesController

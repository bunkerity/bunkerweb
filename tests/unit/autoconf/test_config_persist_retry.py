"""Comparison baselines track persisted writes independently of change notifications (dev 450f2b93a, #4107)."""

from unittest.mock import Mock

import pytest
from test_config import Config, _Api


def _configs(ctrl):
    return {kind: {} for kind in ctrl._supported_config_types}


def _config(kind="docker"):
    api = _Api()
    api.save_config = Mock(return_value={"general"})
    return Config(kind, api_client=api)


@pytest.mark.parametrize("failure", ["return", "raise"])
def test_a_failed_signal_is_retried_without_writing_the_settings_again(failure):
    ctrl = _config()
    api = ctrl._api
    configs = _configs(ctrl)
    services = [{"SERVER_NAME": "app.example.com", "SECURITY_MODE": "block"}]
    assert ctrl.apply([], services, configs=configs)
    api.save_config.reset_mock()
    api.checked_changes.reset_mock()

    api.checked_changes = Mock(
        side_effect=RuntimeError("temporary signaling failure") if failure == "raise" else None, return_value="temporary signaling failure"
    )
    services = [{"SERVER_NAME": "app.example.com", "SECURITY_MODE": "detect"}]
    if failure == "raise":
        with pytest.raises(RuntimeError, match="temporary signaling failure"):
            ctrl.apply([], services, configs=configs)
    else:
        assert ctrl.apply([], services, configs=configs) is False
    api.save_config.assert_called_once()
    assert ctrl._Config__config["app.example.com_SECURITY_MODE"] == "detect"
    assert ctrl.update_needed([], services, configs), "the unacknowledged change must be retried"

    api.checked_changes = Mock(return_value=None)
    api.save_config.reset_mock()
    assert ctrl.apply([], services, configs=configs)
    api.save_config.assert_not_called()
    [call] = api.checked_changes.call_args_list
    assert set(call.args[0]) == {"services", "config"}
    assert call.kwargs["plugins_changes"] == {"general"}
    assert not ctrl.has_pending_work()
    assert not ctrl.update_needed([], services, configs)


@pytest.mark.parametrize("failure", ["return", "raise"])
def test_a_failed_save_is_written_again_by_the_same_input(failure):
    ctrl = _config()
    api = ctrl._api
    configs = _configs(ctrl)
    assert ctrl.apply([], [{"SERVER_NAME": "old.example.com"}], configs=configs)
    services = [{"SERVER_NAME": "new.example.com"}]

    api.save_config = Mock(side_effect=RuntimeError("temporary save failure") if failure == "raise" else None, return_value="temporary save failure")
    if failure == "raise":
        with pytest.raises(RuntimeError, match="temporary save failure"):
            ctrl.apply([], services, configs=configs)
    else:
        assert ctrl.apply([], services, configs=configs) is False
    assert ctrl.update_needed([], services, configs), "update_needed claimed nothing changed after the save failed"

    api.save_config = Mock(return_value={"general"})
    assert ctrl.apply([], services, configs=configs)
    assert api.save_config.call_args.args[0]["SERVER_NAME"] == "new.example.com"
    assert not ctrl.update_needed([], services, configs)


def test_a_committed_save_is_not_rewritten_when_a_later_write_fails():
    ctrl = _config()
    api = ctrl._api
    configs = _configs(ctrl)
    assert ctrl.apply([], [{"SERVER_NAME": "old.example.com"}], configs=configs)
    api.save_config.reset_mock()
    api.save_custom_configs = Mock(return_value="temporary failure")
    services = [{"SERVER_NAME": "new.example.com"}]
    configs = {**configs, "http": {"new.conf": b"# new"}}

    assert ctrl.apply([], services, configs=configs) is False
    api.save_config.assert_called_once()

    api.save_custom_configs = Mock(return_value=None)
    assert ctrl.apply([], services, configs=configs)
    api.save_config.assert_called_once()
    api.save_custom_configs.assert_called_once()
    assert not ctrl.update_needed([], services, configs)


@pytest.mark.parametrize("intent", ["first", "force"])
def test_a_pending_signal_keeps_the_apply_intent(intent):
    ctrl = _config("kubernetes")
    api = ctrl._api
    configs = _configs(ctrl)
    services = [{"SERVER_NAME": "app.example.com", "USE_ANTIBOT": "captcha"}]
    assert ctrl.apply([], services, configs=configs)
    if intent == "force":
        # The label stops being valid: only a forced revalidation notices it.
        api.validate_setting = lambda setting, *_a, **_k: (setting == "SERVER_NAME", "license expired")
    api.checked_changes = Mock(return_value="temporary signaling failure")

    assert ctrl.apply([], services, configs=configs, **{intent: True}) is False
    assert ctrl.update_needed([], services, configs)
    assert ("app.example.com_USE_ANTIBOT" in ctrl._Config__config) is (intent != "force")

    api.checked_changes = Mock(return_value=None)
    api.save_config.reset_mock()
    assert ctrl.apply([], services, configs=configs)
    if intent == "first":
        assert set(api.checked_changes.call_args.args[0]) == {"instances", "services", "custom_configs", "extra_config", "config"}
    else:
        assert "app.example.com_USE_ANTIBOT" not in ctrl._Config__config
    assert not ctrl.has_pending_work()
    assert not ctrl.update_needed([], services, configs)


def test_the_baseline_is_a_snapshot_of_the_caller_data():
    ctrl = _config()
    instances = [{"hostname": "old-instance", "env": {}}]
    services = [{"SERVER_NAME": "old.example.com"}]
    configs = {"http": {"site.conf": b"# old"}}
    assert ctrl.apply(instances, services, configs=configs)
    instances[0]["hostname"] = "new-instance"
    services[0]["SERVER_NAME"] = "new.example.com"
    configs["http"]["site.conf"] = b"# new"

    assert ctrl.update_needed(instances, services, configs)
    assert ctrl.apply(instances, services, configs=configs)
    assert ctrl._api.save_config.call_args.args[0]["SERVER_NAME"] == "new.example.com"
    assert ctrl._api.update_instances.call_args.args[0][0]["hostname"] == "new-instance"
    assert ctrl._api.save_custom_configs.call_args.args[0][0]["value"] == "# new"


@pytest.mark.parametrize(
    ("writer", "failure", "instances_saved", "settings_saved", "configs_saved"),
    [
        ("update_instances", "return", False, True, True),
        ("update_instances", "raise", False, False, False),
        ("save_config", "return", True, False, True),
        ("save_config", "raise", True, False, False),
        ("save_custom_configs", "return", True, True, False),
        ("save_custom_configs", "raise", True, True, False),
        ("checked_changes", "return", True, True, True),
        ("checked_changes", "raise", True, True, True),
    ],
)
def test_each_write_advances_only_its_own_baseline(writer, failure, instances_saved, settings_saved, configs_saved):
    ctrl = _config("kubernetes")
    api = ctrl._api
    assert ctrl.apply([], [{"SERVER_NAME": "old.example.com"}], configs={"http": {}}, extra_config={"SECURITY_MODE": "block"})
    ctrl._settings = {"NEW_SETTING": {}}
    instances = [{"hostname": "new-instance", "env": {}}]
    services = [{"SERVER_NAME": "new.example.com"}]
    configs = {"http": {"new.conf": b"# new"}}
    extra = {"SECURITY_MODE": "detect"}
    original = getattr(api, writer)
    setattr(api, writer, Mock(side_effect=RuntimeError("temporary save failure")) if failure == "raise" else Mock(return_value="temporary save failure"))

    if failure == "raise":
        with pytest.raises(RuntimeError, match="temporary save failure"):
            ctrl.apply(instances, services, configs=configs, extra_config=extra)
    else:
        assert ctrl.apply(instances, services, configs=configs, extra_config=extra) is False

    assert ctrl._Config__instances == (instances if instances_saved else [])
    assert ctrl._Config__services == (services if settings_saved else [{"SERVER_NAME": "old.example.com"}])
    assert ctrl._Config__configs == (configs if configs_saved else {"http": {}})
    assert ctrl._Config__extra_config == (extra if settings_saved else {"SECURITY_MODE": "block"})
    assert ctrl._Config__config["SERVER_NAME"] == ("new.example.com" if settings_saved else "old.example.com")
    assert ctrl.update_needed(instances, services, configs, extra)
    assert ctrl.settings_changed() is not settings_saved

    setattr(api, writer, original)
    assert ctrl.apply(instances, services, configs=configs, extra_config=extra)
    assert not ctrl.update_needed(instances, services, configs, extra)
    assert not ctrl.settings_changed()
    assert api.save_config.call_args.args[0]["SERVER_NAME"] == "new.example.com"
    assert api.update_instances.call_args.args[0] == instances
    assert api.save_custom_configs.call_args.args[0] == [{"value": "# new", "exploded": [None, "http", "new"]}]


@pytest.mark.parametrize("pending", [None, "changes", "plugins", "first", "force"])
def test_the_pending_work_predicate_is_shared_with_update_needed(pending):
    ctrl = _config()
    configs = _configs(ctrl)
    assert ctrl.apply([], [], configs=configs)
    if pending in ("changes", "plugins"):
        getattr(ctrl, f"_unsignaled_{pending}").add("config" if pending == "changes" else "general")
    elif pending:
        setattr(ctrl, f"_pending_{pending}", True)

    assert ctrl.has_pending_work() is (pending is not None)
    assert ctrl.update_needed([], [], configs) is (pending is not None)

"""A refused or failed save does not leave `CONFIG_CHANGED` set.

`main.py` reads a set `CONFIG_CHANGED` as "The last changes have been applied successfully." on the next page, so a
save the API refused was announced as applied: the route sets the flag before the task runs, and every path on which
nothing was stored has to clear it again.
"""

from unittest.mock import Mock, patch

from test_configs_write_permission import SERVICE, configs_route, route_app  # noqa: F401 - fixtures
from test_global_settings_propagation import _MODULE as GLOBAL_SETTINGS, SETTINGS, _stored_config
from test_save_path import env  # noqa: F401 - fixture
from test_service_task_flash_saved import MODULE as SERVICES, data  # noqa: F401 - fixture
from ui_data_fakes import MemoryUIData as _FakeData


def test_a_task_that_raises_clears_the_flag_on_every_page(env):  # noqa: F811
    env.data["CONFIG_CHANGED"] = True

    def task():
        raise RuntimeError("boom")

    env.module.submit_config_task(task)
    env.executor.shutdown(wait=True)

    env.data.load_from_file()
    assert env.data["CONFIG_CHANGED"] is False


def test_a_task_that_returns_leaves_the_flag_alone(env):  # noqa: F811
    env.data["CONFIG_CHANGED"] = True

    env.module.submit_config_task(lambda: None)
    env.executor.shutdown(wait=True)

    env.data.load_from_file()
    assert env.data["CONFIG_CHANGED"] is True


def test_a_refused_global_save_clears_the_flag():
    state = _FakeData(TO_FLASH=[], CONFIG_CHANGED=True)
    bw_config = Mock()
    bw_config.get_config.return_value = _stored_config()
    bw_config.get_plugins_settings.return_value = SETTINGS
    bw_config.check_variables.side_effect = lambda variables, *args, **kwargs: variables
    bw_config.edit_global_conf.return_value = ("The configuration changed meanwhile.", 1)

    with patch.object(GLOBAL_SETTINGS, "BW_CONFIG", bw_config), patch.object(GLOBAL_SETTINGS, "DATA", state), patch.object(
        GLOBAL_SETTINGS, "wait_applying", Mock()
    ):
        GLOBAL_SETTINGS.update_global_config({"SSL_PROTOCOLS": "TLSv1.2"}, False, {}, scope=None)

    assert bw_config.edit_global_conf.called
    assert state["CONFIG_CHANGED"] is False


def test_a_refused_service_save_clears_the_flag(data, monkeypatch):  # noqa: F811
    api = Mock()
    api.get_service.return_value = {"SERVER_NAME": {"value": "app.example.com", "method": "ui"}}
    api.get_configs.return_value = []
    api.get_templates.return_value = {}
    bw_config = Mock()
    bw_config.get_plugins_settings.return_value = {}
    bw_config.check_variables.side_effect = lambda variables, *args, **kwargs: variables
    bw_config.edit_service.return_value = ("The configuration changed meanwhile.", 1)
    monkeypatch.setattr(SERVICES, "API_CLIENT", api)
    monkeypatch.setattr(SERVICES, "BW_CONFIG", bw_config)
    monkeypatch.setattr(SERVICES, "wait_applying", Mock())
    data["CONFIG_CHANGED"] = True

    SERVICES.update_service("app.example.com", {"SERVER_NAME": "app.example.com", "USE_UI": "no"}, False, "easy", "", {})

    assert bw_config.edit_service.called
    data.load_from_file()
    assert data["CONFIG_CHANGED"] is False


def test_a_failed_custom_config_creation_clears_the_flag(configs_route, route_app, monkeypatch):  # noqa: F811
    monkeypatch.setattr(configs_route, "DATA", _FakeData(TO_FLASH=[]))
    configs_route.API_CLIENT.get_config_item.return_value = {}
    configs_route.API_CLIENT.create_config.side_effect = RuntimeError("database is gone")

    with patch("app.utils.current_user", Mock(list_permissions=["read", "write"])):
        route_app.test_client().post("/configs/new", data={"service": SERVICE, "type": "SERVER_HTTP", "name": "other", "value": "# x"})

    assert configs_route.API_CLIENT.create_config.called
    assert configs_route.DATA["CONFIG_CHANGED"] is False

"""A service save the UI refuses writes nothing: not the settings, and not the custom configurations posted with them (wave 30, lane L-UI-SAVE2).

`update_service` makes two writes in order: the service settings (`BW_CONFIG.new_service` / `edit_service`, one guarded `save_config`) and then the
custom configurations (`API_CLIENT.bulk_save_configs`). The second used to be skipped only for a refused RENAME. A refusal for any other reason (a
stale token, a post that names no original service, an API error) still wrote the configs while the page said nothing was saved. Every test drives
the real route handler and the real `update_service`; only the API behind them is fake.
"""

import sys
from pathlib import Path
from unittest.mock import Mock, patch

import pytest
from flask import get_flashed_messages

from app.api_client import ApiClientError  # type: ignore  (src/ui on path via the ui conftest)

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_easy_and_scoped_saves import (  # noqa: E402
    FORM,
    MODULE,
    STALE,
    WRITER,
    _easy_form_fields,
    _easy_save_world,
    _flashed,
    _scoped_service_world,
)

CONFIG_KEY = "CUSTOM_CONF_HTTP_mine"
CONFIG_BODY = "# posted with the refused save\n"


def _messages(data):
    """Every message the operator is shown: the task's queued flashes and the ones the route flashed itself."""
    return _flashed(data) + get_flashed_messages()


def test_a_post_that_names_no_original_service_writes_neither_the_service_nor_its_configs(monkeypatch):
    app, config, data = _easy_save_world(monkeypatch)
    posted = {key: value for key, value in _easy_form_fields().items() if key != "OLD_SERVER_NAME"} | {"RATE": "9r/s", CONFIG_KEY: CONFIG_BODY}

    with app.test_request_context("/services/app.example.com?mode=easy", method="POST", data=posted):
        MODULE.services_service_page.__wrapped__("app.example.com")
        messages = _messages(data)

    assert not config.gen_conf.called
    MODULE.API_CLIENT.bulk_save_configs.assert_not_called()
    assert any("original name" in message for message in messages), messages


def test_a_post_that_names_no_original_service_is_refused_before_anything_is_queued(monkeypatch):
    app, config, data = _easy_save_world(monkeypatch)
    queued = Mock()
    monkeypatch.setattr(MODULE, "submit_config_task", queued)
    posted = {key: value for key, value in _easy_form_fields().items() if key != "OLD_SERVER_NAME"} | {CONFIG_KEY: CONFIG_BODY}

    with app.test_request_context("/services/app.example.com?mode=easy", method="POST", data=posted):
        response = MODULE.services_service_page.__wrapped__("app.example.com")
        messages = get_flashed_messages()

    assert not queued.called
    assert response.status_code == 302
    assert any("original name" in message for message in messages), messages
    assert data.get("RELOADING") is not True


@pytest.mark.parametrize(
    ("url", "view", "arguments"),
    [
        ("/services/svc.test/plugins/general", "services_plugin_page", ("svc.test", "general")),
        ("/services/svc.test/templates/tpl", "services_template_page", ("svc.test", "tpl")),
    ],
    ids=["plugin-page", "template-page"],
)
def test_the_scoped_pages_refuse_a_post_that_names_no_original_service_before_anything_is_queued(monkeypatch, url, view, arguments):
    app, world, data = _scoped_service_world(monkeypatch)
    world.rival = None
    queued = Mock()
    monkeypatch.setattr(MODULE, "submit_config_task", queued)
    posted = {key: value for key, value in FORM.items() if key != "OLD_SERVER_NAME"} | {CONFIG_KEY: CONFIG_BODY}

    with app.test_request_context(url, method="POST", data=posted), patch("app.utils.current_user", WRITER):
        getattr(MODULE, view).__wrapped__(*arguments)
        messages = get_flashed_messages()

    assert not queued.called
    assert world.saved == []
    assert any("original name" in message for message in messages), messages


def test_a_template_save_overtaken_by_another_change_writes_neither_the_service_nor_its_configs(monkeypatch):
    app, world, data = _scoped_service_world(monkeypatch)

    with app.test_request_context("/services/svc.test/templates/tpl", method="POST", data=FORM | {CONFIG_KEY: CONFIG_BODY}), patch(
        "app.utils.current_user", WRITER
    ):
        MODULE.services_template_page.__wrapped__("svc.test", "tpl")

    assert world.saved == [], "the settings went through over the change another session made"
    MODULE.API_CLIENT.bulk_save_configs.assert_not_called()
    assert any("modified by another change" in message for message in _flashed(data)), _flashed(data)


def test_an_easy_save_overtaken_by_another_change_writes_neither_the_service_nor_its_configs(monkeypatch):
    app, config, data = _easy_save_world(monkeypatch)
    MODULE.API_CLIENT.save_config.side_effect = ApiClientError(STALE, 409)
    config.gen_conf = lambda *args, **kwargs: STALE  # the real `Config.gen_conf` answers a refused save with the API's message
    posted = _easy_form_fields() | {"RATE": "9r/s", CONFIG_KEY: CONFIG_BODY}

    with app.test_request_context("/services/app.example.com?mode=easy", method="POST", data=posted):
        MODULE.services_service_page.__wrapped__("app.example.com")

    MODULE.API_CLIENT.bulk_save_configs.assert_not_called()
    assert any("modified by another change" in message for message in _flashed(data)), _flashed(data)


def test_a_service_save_the_api_refuses_for_any_other_reason_writes_no_configs_either(monkeypatch):
    app, world, data = _scoped_service_world(monkeypatch)
    world.rival = None
    MODULE.API_CLIENT.save_config.side_effect = ApiClientError("The API refused this save", 400)

    with app.test_request_context("/services/svc.test/templates/tpl", method="POST", data=FORM | {CONFIG_KEY: CONFIG_BODY}), patch(
        "app.utils.current_user", WRITER
    ):
        MODULE.services_template_page.__wrapped__("svc.test", "tpl")

    MODULE.API_CLIENT.bulk_save_configs.assert_not_called()
    assert any("The API refused this save" in message for message in _flashed(data)), _flashed(data)


def test_a_save_nobody_refused_still_writes_its_configs_after_the_service(monkeypatch):
    """The control: the gate is the refusal, not the configs."""
    app, world, data = _scoped_service_world(monkeypatch)
    world.rival = None
    order = []
    MODULE.API_CLIENT.save_config.side_effect = lambda *args, **kwargs: (order.append("settings"), {"changed_plugins": []})[1]
    MODULE.API_CLIENT.bulk_save_configs.side_effect = lambda *args, **kwargs: (order.append("configs"), {})[1]

    with app.test_request_context("/services/svc.test/templates/tpl", method="POST", data=FORM | {CONFIG_KEY: CONFIG_BODY}), patch(
        "app.utils.current_user", WRITER
    ):
        MODULE.services_template_page.__wrapped__("svc.test", "tpl")

    assert order == ["settings", "configs"], _flashed(data)

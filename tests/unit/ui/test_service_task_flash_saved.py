"""A service task's flash is written to the shared file the moment it is queued.

`DATA["TO_FLASH"].append(...)` changes the worker's own copy of the list, and `UIData` only writes on
`__setitem__`. The loading page polls every two seconds and each poll runs `DATA.load_from_file()`, which
swaps the list for the file's. A confirmation (or an error) appended just before the task's final write
could vanish, so "Put online" and "Move to draft" ended with no message. Routes/instances.py fixed the same
loss for "Reload Instance"; these tests pin it for the service tasks.

The race is injected, not waited for: `_RacyData` reloads the file right before every write that is not the
flash queue's own, which is what a poll served by another thread of the same worker does between the append
and the task's next write.
"""

import json
from concurrent.futures import Future
from pathlib import Path
from unittest.mock import Mock

import pytest
from flask import Flask

from app.models.ui_data import UIData  # type: ignore  (src/ui on path via the ui conftest)
from test_save_scope import _import_services_module

MODULE = _import_services_module()

SERVICE = "fs-flash.example.com"


class _RacyData(UIData):
    """A UIData whose every write but the flash queue's own is preceded by another thread's `load_from_file()`."""

    def __setitem__(self, key, value):
        if key != "TO_FLASH":
            self.load_from_file()
        super().__setitem__(key, value)

    def update(self, *args, **kwargs):
        self.load_from_file()
        super().update(*args, **kwargs)


@pytest.fixture
def data(tmp_path, monkeypatch):
    path = tmp_path / "ui_data.json"
    path.write_text(json.dumps({"TO_FLASH": [], "RELOADING": False, "CONFIG_CHANGED": False}))
    racy = _RacyData(path)
    monkeypatch.setattr(MODULE, "DATA", racy)
    return racy


def _saved_flashes(data):
    return [(flash["type"], flash["content"]) for flash in json.loads(Path(data.file_path).read_text())["TO_FLASH"]]


@pytest.fixture
def client(data, monkeypatch):
    app = Flask(__name__)
    app.secret_key = "test"  # nosec B105 - unit test
    monkeypatch.setattr(MODULE, "wait_applying", Mock())
    monkeypatch.setattr(MODULE, "handle_error", lambda message, *_args, **_kwargs: (message, 400))
    monkeypatch.setattr(MODULE, "verify_data_in_form", lambda **_kwargs: True)
    monkeypatch.setattr(MODULE, "is_readonly_request", lambda api_readonly: api_readonly)
    MODULE.API_CLIENT.readonly = False
    MODULE.API_CLIENT.reset_mock()
    MODULE.BW_CONFIG.reset_mock()
    MODULE.BW_CONFIG.get_config.return_value = {}
    MODULE.BW_CONFIG.gen_conf.return_value = None

    def run_inline(task, *args, **kwargs):
        task(*args, **kwargs)
        future = Future()
        future.set_result(None)
        return future

    monkeypatch.setattr(MODULE, "submit_config_task", run_inline)
    app.add_url_rule("/services/convert", view_func=MODULE.services_convert.__wrapped__, methods=["POST"])
    app.add_url_rule("/services/delete", view_func=MODULE.services_delete.__wrapped__, methods=["POST"])
    app.add_url_rule("/loading", view_func=lambda: "loading", endpoint="loading")
    app.add_url_rule("/services", view_func=lambda: "services", endpoint="services.services_page")
    app.add_url_rule("/services/<string:service>", view_func=lambda service: service, endpoint="services.services_service_page")
    with app.test_client() as test_client:
        yield test_client


def _service(**overrides):
    return {"id": SERVICE, "method": "ui", "is_draft": True, **overrides}


@pytest.mark.parametrize("convert_to, is_draft", [("online", True), ("draft", False)])
def test_the_converted_flash_survives_a_reload_before_the_final_write(client, data, convert_to, is_draft):
    MODULE.API_CLIENT.get_services.return_value = [_service(is_draft=is_draft)]

    response = client.post("/services/convert", data={"services": SERVICE, "convert_to": convert_to, "return_to": "service"})

    assert response.status_code == 302
    assert MODULE.API_CLIENT.save_config.called
    flashes = _saved_flashes(data)
    assert [kind for kind, _ in flashes] == ["success"], flashes
    assert SERVICE in flashes[0][1], flashes


def test_the_refusal_flash_of_a_convert_survives_too(client, data):
    """Already online: nothing to convert, and the error that says so must reach the page."""
    MODULE.API_CLIENT.get_services.return_value = [_service(is_draft=False)]

    client.post("/services/convert", data={"services": SERVICE, "convert_to": "online"})

    assert not MODULE.API_CLIENT.save_config.called
    assert [kind for kind, _ in _saved_flashes(data)] == ["error", "error"], _saved_flashes(data)


def test_the_deleted_flash_survives_a_reload_before_the_final_write(client, data):
    MODULE.API_CLIENT.get_services.return_value = [_service(is_draft=False)]

    client.post("/services/delete", data={"services": SERVICE})

    assert MODULE.BW_CONFIG.gen_conf.called
    flashes = _saved_flashes(data)
    assert [kind for kind, _ in flashes] == ["success"], flashes
    assert SERVICE in flashes[0][1], flashes


def test_a_flash_keeps_its_other_keys_in_the_file(data):
    """`save: False` marks a toast kept out of the notification history; the helper must not drop it."""
    MODULE.flash_from_task(data, {"content": "later", "type": "success", "save": False})

    stored = json.loads(Path(data.file_path).read_text())["TO_FLASH"]
    assert stored == [{"content": "later", "type": "success", "save": False}]


def test_a_failed_custom_config_save_flash_survives(data, monkeypatch):
    """The save task (`update_service`) queues its error the same way."""
    api = Mock()
    api.get_service.return_value = {"SERVER_NAME": {"value": "app.example.com", "method": "ui"}}
    api.get_configs.return_value = []
    api.get_templates.return_value = {}
    api.bulk_save_configs.side_effect = RuntimeError("database is gone")
    bw_config = Mock()
    bw_config.get_plugins_settings.return_value = {}
    bw_config.check_variables.side_effect = lambda variables, *args, **kwargs: variables
    bw_config.edit_service.return_value = ("Configuration saved", None)
    monkeypatch.setattr(MODULE, "API_CLIENT", api)
    monkeypatch.setattr(MODULE, "BW_CONFIG", bw_config)
    monkeypatch.setattr(MODULE, "wait_applying", Mock())

    MODULE.update_service(
        "app.example.com",
        {"SERVER_NAME": "app.example.com", "USE_UI": "no", "CUSTOM_CONF_SERVER_HTTP_test": "# hello"},
        False,
        "easy",
        "",
        {},
    )

    assert api.bulk_save_configs.called, "the bulk-save branch was never reached -- this test proves nothing"
    kinds = [kind for kind, _ in _saved_flashes(data)]
    assert "error" in kinds and "success" not in kinds, _saved_flashes(data)

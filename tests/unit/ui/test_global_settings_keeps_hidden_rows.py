"""A Global Settings save must keep the stored rows of the settings the page may not edit.

The page never posts ``USE_TEMPLATE`` & co, and its full save deletes every editable global row missing from the config: a template
stored through the API vanished with every value it supplied. Real database, real ``Config``, real route and ``check_variables``.
"""

import json
import logging
import sys
from importlib import import_module
from pathlib import Path
from types import ModuleType
from unittest.mock import MagicMock

import pytest
from flask import Flask
from Database import STALE_CONFIG_MESSAGE  # type: ignore
from model import Global_values, Services_settings  # type: ignore

from app.models.config import Config
from app.utils import get_blacklisted_settings

from fixtures.seed import add_global_value, session

SRC = Path(__file__).resolve().parents[3] / "src" / "common"
if str(SRC / "gen") not in sys.path:
    sys.path.append(str(SRC / "gen"))

from Configurator import Configurator  # type: ignore  # noqa: E402

SERVICE = "app.example.com"
TEMPLATE = {"USE_ANTIBOT": "turnstile", "ANTIBOT_TURNSTILE_SITEKEY": "site", "ANTIBOT_TURNSTILE_SECRET": "secret"}
# Every stored setting the page blacklists, SERVER_NAME and DATABASE_URI aside: the save writes those itself.
HIDDEN = {
    "USE_TEMPLATE": "mine",
    "IS_LOADING": "yes",
    "IS_DRAFT": "yes",
    "AUTOCONF_MODE": "yes",
    "SWARM_MODE": "yes",
    "KUBERNETES_MODE": "yes",
    "BUNKERWEB_INSTANCES": "10.0.0.1",
    "DATABASE_URI_READONLY": "sqlite:////tmp/ro.db",
}


def _rows(db):
    with session(db) as s:
        return {("", r.setting_id, r.value, r.method, r.is_draft) for r in s.query(Global_values)} | {
            (r.service_id, r.setting_id, r.value, r.method, r.is_draft) for r in s.query(Services_settings)
        }


@pytest.fixture
def stored(db):
    """A booted instance with one service and a template that supplies antibot keys."""
    conf = Configurator(str(SRC / "settings.json"), str(SRC / "core"), [], [], {"MULTISITE": "yes", "SERVER_NAME": SERVICE}, logging.getLogger("t"))
    ok, err = db.init_tables([conf.get_settings(), conf.get_plugins("core"), conf.get_plugins("external"), conf.get_plugins("pro")])
    assert not err, err
    assert db.initialize_db(version="1.6.20", integration="Docker") == ""
    db.save_config(conf.get_config(db, first_run=False), "scheduler", changed=False, explicit_keys=conf.explicit_keys)
    assert db.create_template("mine", name="mine", settings=TEMPLATE, steps=[{"title": "S", "settings": list(TEMPLATE)}]) == ""
    return db


def _wire(monkeypatch, tmp_path, db, route_name, during_wait=lambda: None):
    """The ``route_name`` route module on a real ``Database`` and ``Config``, with what ``save_config`` returned and the UI data."""
    data = type("Data", (dict,), {"load_from_file": lambda self: None, "file_path": tmp_path / "ui_data.json"})(TO_FLASH=[])
    bw_config = Config.__new__(Config)
    bw_config._Config__db, bw_config._Config__data, bw_config._Config__ignore_regex_check, bw_config._Config__plugins_cache = db, data, False, {}
    bw_config._Config__settings = json.loads((SRC / "settings.json").read_text(encoding="utf-8"))
    changed_plugins = []
    save_config = db.save_config
    monkeypatch.setattr(db, "save_config", lambda *a, **k: changed_plugins.append(save_config(*a, **k)) or changed_plugins[-1])

    deps = ModuleType("app.dependencies")  # the real one would build a database at import time
    deps.__getattr__ = lambda name: MagicMock()
    deps.DB, deps.DATA, deps.BW_CONFIG = db, data, bw_config
    monkeypatch.setitem(sys.modules, "app.dependencies", deps)
    for name in [name for name in sys.modules if name.startswith("app.routes")]:
        monkeypatch.delitem(sys.modules, name)
    route = import_module(f"app.routes.{route_name}")
    monkeypatch.setattr(route, "submit_config_task", lambda task, *args: task(*args))
    monkeypatch.setattr(route, "wait_applying", during_wait)
    monkeypatch.setattr(route, "url_for", lambda *args, **kwargs: "/x")
    return route, changed_plugins, data


def _save(monkeypatch, tmp_path, db, mode, extra, **wiring):
    """Post what the page posts (stored, editable values, plus ``extra``) and return the changed plugins and the flashed messages."""
    config = db.get_config(global_only=True, methods=True)
    fields = {k: v["value"] for k, v in config.items() if v["method"] != "default" and k not in get_blacklisted_settings(True)} | extra
    if mode == "raw":
        fields |= {"RAW_PRESENT_SETTINGS": json.dumps(list(fields)), "RAW_DRAFT_SETTINGS": "[]"}
    route, changed_plugins, data = _wire(monkeypatch, tmp_path, db, "global_settings", **wiring)
    with Flask(__name__).test_request_context(f"/global-settings?mode={mode}", method="POST", data=fields | {"csrf_token": "x"}):
        route.global_settings_page.__wrapped__()
    return changed_plugins, data["TO_FLASH"]


@pytest.mark.parametrize("method, is_draft", [("api", False), ("ui", False), ("scheduler", False), ("autoconf", False), ("api", True)])
@pytest.mark.parametrize("mode", ["advanced", "raw"])
def test_save_leaves_the_rows_the_page_cannot_edit(stored, monkeypatch, tmp_path, mode, method, is_draft):
    for setting_id, value in HIDDEN.items():
        add_global_value(stored, setting_id=setting_id, value=value, method=method)
    if is_draft:
        with session(stored) as s:
            s.query(Global_values).filter(Global_values.setting_id.in_(HIDDEN)).update({"is_draft": True})
    before = _rows(stored)

    changed_plugins, flashed = _save(monkeypatch, tmp_path, stored, mode, {"LOG_LEVEL": "info"})

    assert [message for message in flashed if message["type"] == "error"] == []
    assert before - _rows(stored) == set()
    assert _rows(stored) - before == {("", "LOG_LEVEL", "info", "ui", False)}
    assert changed_plugins == [{"general"}]
    if not is_draft:
        config = stored.get_config(methods=False)
        assert {key: config[f"{SERVICE}_{key}"] for key in TEMPLATE} == TEMPLATE


def test_a_template_typed_in_raw_is_still_refused(stored, monkeypatch, tmp_path):
    add_global_value(stored, setting_id="USE_TEMPLATE", value="mine", method="api")
    before = _rows(stored)

    changed_plugins, flashed = _save(monkeypatch, tmp_path, stored, "raw", {"USE_TEMPLATE": "low"})

    assert {"content": "Variable USE_TEMPLATE is not editable, ignoring it.", "type": "error"} in flashed
    assert (changed_plugins, _rows(stored)) == ([], before)


def _api_sets_a_template_after_the_first_read(monkeypatch, db, is_snapshot):
    """The API stores ``USE_TEMPLATE`` right after the first read ``is_snapshot`` accepts, before that reader saves."""
    read, save, after = db.get_config, db.save_config, []

    def read_then_compete(*args, **kwargs):
        snapshot = read(*args, **kwargs)
        if not after and is_snapshot(kwargs):
            assert isinstance(save({"USE_TEMPLATE": "mine"}, "api", changed=True, skip_service_management=True, partial=True), set)
            after.append(_rows(db))
        return snapshot

    monkeypatch.setattr(db, "get_config", read_then_compete)
    return after


@pytest.mark.parametrize("mode", ["advanced", "raw"])
def test_a_save_older_than_an_api_change_is_refused(stored, monkeypatch, tmp_path, mode):
    # The save task's own snapshot is the first read that is not restricted to the global settings.
    after = _api_sets_a_template_after_the_first_read(monkeypatch, stored, lambda kwargs: not kwargs.get("global_only"))

    changed_plugins, flashed = _save(monkeypatch, tmp_path, stored, mode, {"LOG_LEVEL": "info", "PRO_LICENSE_KEY": "new"})

    assert ("", "USE_TEMPLATE", "mine", "api", False) in _rows(stored)
    assert _rows(stored) == after[0]
    assert changed_plugins == [STALE_CONFIG_MESSAGE]
    assert flashed == [{"content": STALE_CONFIG_MESSAGE, "type": "error"}]


def test_a_license_key_save_older_than_an_api_change_is_refused(stored, monkeypatch, tmp_path):
    after = _api_sets_a_template_after_the_first_read(monkeypatch, stored, lambda kwargs: True)
    route, changed_plugins, data = _wire(monkeypatch, tmp_path, stored, "pro")
    monkeypatch.setattr(route, "flash", MagicMock())

    with Flask(__name__).test_request_context("/pro/key", method="POST", data={"PRO_LICENSE_KEY": "new"}):
        route.pro_key.__wrapped__()

    assert changed_plugins == [STALE_CONFIG_MESSAGE]
    assert _rows(stored) == after[0]
    assert data["TO_FLASH"] == [{"content": STALE_CONFIG_MESSAGE, "type": "error"}]
    assert data["CONFIG_CHANGED"] is False
    assert "PRO_LOADING" not in data
    route.flash.assert_not_called()


@pytest.mark.parametrize("writer", ["api", "scheduler"])
@pytest.mark.parametrize("mode", ["advanced", "raw"])
def test_a_setting_stored_while_the_save_waits_for_the_scheduler(stored, monkeypatch, tmp_path, mode, writer):
    """An API write makes the posted form stale, so the save is refused; a scheduler write does not."""

    def write():
        assert isinstance(stored.save_config({"USE_GZIP": "yes"}, writer, changed=True, skip_service_management=True, partial=True), set)

    changed_plugins, flashed = _save(monkeypatch, tmp_path, stored, mode, {"LOG_LEVEL": "info"}, during_wait=write)

    assert ("", "USE_GZIP", "yes", writer, False) in _rows(stored)
    saved = ("", "LOG_LEVEL", "info", "ui", False) in _rows(stored)
    errors = [message["content"] for message in flashed if message["type"] == "error"]
    # changed_plugins[0] is the writer's own save.
    if writer == "api":
        assert (saved, errors, changed_plugins[1:]) == (False, [STALE_CONFIG_MESSAGE], [STALE_CONFIG_MESSAGE])
    else:
        assert (saved, errors) == (True, []) and "general" in changed_plugins[1]

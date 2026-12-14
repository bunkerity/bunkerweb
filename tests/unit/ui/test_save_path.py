"""FIX-SAVEPATH: a UI save either persists or says it did not.

Four defects of the executor-backed save path (the work a route hands to `CONFIG_TASKS_EXECUTOR` while the
browser sits on /loading), found by the wave-28 UI audit:

* B-02: a save waiting on the scheduler (`wait_applying`, 120 s) outlived the 30 s gunicorn gives a recycled
  worker, so the task was killed and the API write never happened, with no error. The wait is bounded now, a
  task that dies anyway is reported, and a flash a task appends in memory is no longer thrown away.
* B-03: a create the UI already knows to be invalid (duplicate name) was queued, spun on /loading and landed
  on the existing config's page. It is refused on the form now, what was typed kept.
* B-04: `/check_reloading` called the API on every poll, even while a save was running.
* B-14: every request marked the session as seen through the API.

`SAVEPATH_UTILS_PATH` and `SAVEPATH_CONFIGS_PATH` point the suite at another copy of `routes/utils.py` and `routes/configs.py`: the failing-first run feeds them
the file as it was at HEAD.
"""

import importlib.util
import os
import sys
from fcntl import LOCK_EX, flock
from json import loads
from pathlib import Path
from threading import Barrier, Event
from time import time
from types import ModuleType
from typing import Dict, List
from unittest.mock import Mock, patch
from concurrent.futures import ThreadPoolExecutor

import pytest
from flask import Flask
from flask_login import LoginManager, current_user, login_required

from test_before_request_env import _app, _metadata
from test_session_plumbing import MAIN, _shipped

REPO = Path(__file__).resolve().parents[3]
UTILS_PATH = Path(os.environ.get("SAVEPATH_UTILS_PATH", REPO / "src" / "ui" / "app" / "routes" / "utils.py"))
CONFIGS_PATH = Path(os.environ.get("SAVEPATH_CONFIGS_PATH", REPO / "src" / "ui" / "app" / "routes" / "configs.py"))


def _stubs(**dependencies_attrs):
    dependencies = ModuleType("app.dependencies")
    for key, value in dependencies_attrs.items():
        setattr(dependencies, key, value)
    qrcode = ModuleType("qrcode")
    qrcode_main = ModuleType("qrcode.main")
    qrcode_main.QRCode = Mock()
    return {"app.dependencies": dependencies, "qrcode": qrcode, "qrcode.main": qrcode_main}


@pytest.fixture
def env(tmp_path):
    """The real `routes/utils.py` over a real `UIData` file and a real executor."""
    from app.models.ui_data import UIData

    data = UIData(tmp_path / "ui_data.json")
    data["TO_FLASH"] = []
    executor = ThreadPoolExecutor(max_workers=2)
    api = Mock()
    api.get_metadata.return_value = {}
    modules = _stubs(API_CLIENT=api, BW_CONFIG=Mock(), DATA=data, CONFIG_TASKS_EXECUTOR=executor)
    name = "app.routes._save_path_utils_under_test"
    spec = importlib.util.spec_from_file_location(name, UTILS_PATH)
    module = importlib.util.module_from_spec(spec)
    modules[name] = module
    with patch.dict(sys.modules, modules):
        spec.loader.exec_module(module)
        yield SimpleNamespace(module=module, data=data, api=api, executor=executor, marker_dir=tmp_path / "config_tasks")
    executor.shutdown(wait=True)


class SimpleNamespace:
    def __init__(self, **kwargs):
        self.__dict__.update(kwargs)


def _stored(env):
    return loads(env.data.file_path.read_text())


@pytest.mark.parametrize("consumed", [False, True])
def test_an_unrelated_write_from_a_stale_worker_preserves_the_disk_queue(env, consumed):
    entry = {"content": "Refused save", "type": "error", "save": False}
    if consumed:
        env.data["TO_FLASH"] = [entry]
    other_worker = type(env.data)(env.data.file_path)

    env.data["TO_FLASH"] = [] if consumed else [entry]
    other_worker["READONLY_MODE"] = False

    assert _stored(env)["TO_FLASH"] == ([] if consumed else [entry])


def test_independent_workers_enqueue_and_drain_each_entry_once(env):
    entries = [{"content": str(number), "type": "error", "save": False} for number in range(20)]
    barrier = Barrier(4)

    def enqueue(entries_for_worker):
        worker = type(env.data)(env.data.file_path)
        barrier.wait(timeout=5)
        for entry in entries_for_worker:
            worker.enqueue_flash(entry)

    with ThreadPoolExecutor(max_workers=4) as executor:
        list(executor.map(enqueue, (entries[index::4] for index in range(4))))

        def drain(_):
            worker = type(env.data)(env.data.file_path)
            barrier.wait(timeout=5)
            return worker.drain_flashes()

        results = list(executor.map(drain, range(4)))

    assert sum(bool(result) for result in results) == 1
    assert sorted((entry for result in results for entry in result), key=lambda entry: int(entry["content"])) == entries
    assert _stored(env)["TO_FLASH"] == []


# --------------------------------------------------------------------------------------------
# B-02: what a save leaves behind when it fails
# --------------------------------------------------------------------------------------------
def test_a_flash_is_persisted_before_the_task_finishes(env):
    def task():
        env.module.flash_from_task(env.data, {"content": "Could not save the thing", "type": "error"})
        return _stored(env)["TO_FLASH"]

    future = env.module.submit_config_task(task)
    assert [f["content"] for f in future.result(timeout=5)] == ["Could not save the thing"]
    env.executor.shutdown(wait=True)

    assert [f["content"] for f in _stored(env)["TO_FLASH"]] == ["Could not save the thing"]


def test_a_task_that_raises_tells_the_user(env):
    def task():
        raise RuntimeError("API down")

    env.module.submit_config_task(task)
    env.executor.shutdown(wait=True)

    flashes = _stored(env)["TO_FLASH"]
    assert len(flashes) == 1 and flashes[0]["type"] == "error", flashes
    assert _stored(env)["RELOADING"] is False


def test_a_flash_already_written_is_not_duplicated(env):
    def task():
        env.module.flash_from_task(env.data, {"content": "Created it", "type": "success"})
        env.data["RELOADING"] = False

    env.module.submit_config_task(task)
    env.executor.shutdown(wait=True)

    assert [f["content"] for f in _stored(env)["TO_FLASH"]] == ["Created it"]


def test_a_stale_in_memory_flash_is_not_resurrected(env):
    """Only what the task added counts: an old entry another worker already showed stays gone."""
    env.data["TO_FLASH"] = [{"content": "old", "type": "success"}]
    env.module.submit_config_task(lambda: None)
    other_worker = type(env.data)(env.data.file_path)
    other_worker.drain_flashes()
    env.executor.shutdown(wait=True)

    assert _stored(env)["TO_FLASH"] == []


def test_a_save_waiting_for_the_scheduler_stops_waiting_before_gunicorn_kills_the_worker(env, monkeypatch):
    """`wait_applying` ran 120 s; the arbiter kills a recycled worker 30 s after its last heartbeat."""
    env.api.get_metadata.return_value = {"custom_configs_changed": True}
    clock = [0.0]
    sleeps = []

    def fake_sleep(seconds):
        clock[0] += seconds
        sleeps.append(seconds)
        assert len(sleeps) <= 40, "still waiting for the scheduler after 40 s"

    monkeypatch.setattr(env.module, "monotonic", lambda: clock[0], raising=False)
    monkeypatch.setattr(env.module, "sleep", fake_sleep)

    env.module.wait_applying()

    assert len(sleeps) <= 31, sleeps


def test_a_save_does_not_wait_when_the_scheduler_is_idle(env, monkeypatch):
    sleeps = []
    monkeypatch.setattr(env.module, "sleep", sleeps.append)

    env.module.wait_applying()

    assert sleeps == []


def _marker(env, age):
    env.marker_dir.mkdir(parents=True, exist_ok=True)
    marker = env.marker_dir / "deadbeef"
    marker.write_text("")
    stamp = time() - age
    os.utime(marker, (stamp, stamp))
    return marker


def test_a_marker_nobody_holds_is_a_lost_save_and_is_reported_once(env):
    """The worker died mid-save: the marker is left, unlocked. The old code deleted it without a word."""
    marker = _marker(env, age=100)
    env.data["RELOADING"] = True

    assert env.module.active_config_tasks() == 0
    assert not marker.exists()
    flashes = _stored(env)["TO_FLASH"]
    assert len(flashes) == 1 and flashes[0]["type"] == "error", flashes
    assert _stored(env)["RELOADING"] is False

    assert env.module.active_config_tasks() == 0
    assert len(_stored(env)["TO_FLASH"]) == 1, "reported a second time"


def test_a_marker_held_by_a_live_task_is_never_a_lost_save(env):
    marker = _marker(env, age=100)
    with marker.open("r") as handle:
        flock(handle, LOCK_EX)
        assert env.module.active_config_tasks() == 1
    assert marker.exists()
    assert _stored(env)["TO_FLASH"] == []


def test_a_young_unlocked_marker_is_the_gap_between_create_and_lock(env):
    marker = _marker(env, age=0)

    assert env.module.active_config_tasks() == 1
    assert marker.exists()
    assert _stored(env)["TO_FLASH"] == []


# --------------------------------------------------------------------------------------------
# B-04: the loading page's poll
# --------------------------------------------------------------------------------------------
def test_the_poll_does_not_call_the_api_while_a_save_runs(env):
    marker = _marker(env, age=100)
    with marker.open("r") as handle:
        flock(handle, LOCK_EX)
        assert env.module.reloading_state() is True
    env.api.get_metadata.assert_not_called()


@pytest.fixture
def poll_client(env):
    env.api.get_metadata.return_value = _metadata()
    user = SimpleNamespace(
        is_authenticated=True, totp_secret=None, theme="light", language="en", list_permissions=["read"], admin=False, get_id=lambda: "viewer"
    )
    env.flashed = []
    app = _app(_metadata(), env.data, env.flashed)
    login_manager = LoginManager(app)
    login_manager.user_loader(lambda _: user)
    namespace = app.before_request_funcs[None][0].__globals__
    namespace.update(
        current_user=current_user,
        login_required=login_required,
        API_CLIENT=env.api,
        active_config_tasks=env.module.active_config_tasks,
        reloading_state=env.module.reloading_state,
    )
    namespace["perf"].server_timing.return_value = ""
    app.config.update(AFTER_REQUEST_HOOKS=[], TEARDOWN_REQUEST_HOOKS=[])
    _shipped(MAIN, ("check_reloading", "set_security_headers", "teardown_request"), namespace)
    return app.test_client()


def test_task_flash_survives_poll_and_is_delivered_once(env, poll_client):
    namespace = dict(DATA=env.data, translated=lambda *_args, **_kwargs: None, Dict=Dict, List=List, flash_from_task=env.module.flash_from_task)
    _shipped(CONFIGS_PATH, ("flash_import_results",), namespace)
    queued = Event()
    finish = Event()

    def task():
        namespace["flash_import_results"]({"parse_errors": ["refused config"]})
        queued.set()
        assert finish.wait(timeout=5)

    with poll_client.session_transaction() as session:
        session["_user_id"] = "viewer"
    future = env.module.submit_config_task(task)
    try:
        assert queued.wait(timeout=5)
        assert poll_client.get("/check_reloading").json == {"reloading": True}
        # Consume the result before the finish callback can run.
        assert poll_client.get("/templates").status_code == 200
        assert env.flashed == [("error", "Import warning: refused config")]
    finally:
        finish.set()
        env.executor.shutdown(wait=True)

    future.result()
    assert poll_client.get("/templates").status_code == 200
    assert env.flashed == [("error", "Import warning: refused config")]
    assert _stored(env)["TO_FLASH"] == []


@pytest.mark.parametrize("finish_during_request", [False, True])
def test_poll_request_skips_metadata_while_a_save_runs(env, poll_client, finish_during_request):
    marker = _marker(env, age=100)
    env.data.update({"RELOADING": True, "LAST_RELOAD": time() - 10})
    with poll_client.session_transaction() as session:
        session["_user_id"] = "viewer"

    with marker.open("r") as handle:
        flock(handle, LOCK_EX)
        if finish_during_request:
            poll_client.application.config["BEFORE_REQUEST_HOOKS"] = [lambda: marker.unlink(missing_ok=True)]
        response = poll_client.get("/check_reloading")
        assert response.json == {"reloading": True}
        env.api.get_metadata.assert_not_called()

    marker.unlink(missing_ok=True)
    response = poll_client.get("/check_reloading")
    assert response.json == {"reloading": False}
    env.api.get_metadata.assert_called()


def test_poll_request_still_checks_login_and_session(env, poll_client):
    marker = _marker(env, age=100)
    with marker.open("r") as handle:
        flock(handle, LOCK_EX)
        assert poll_client.get("/check_reloading").status_code == 401
        with poll_client.session_transaction() as session:
            session["_user_id"] = "viewer"
            session["user_agent"] = "other browser"
        assert poll_client.get("/check_reloading").status_code == 403


def test_metadata_is_still_fetched_on_other_routes_while_a_save_runs(env, poll_client):
    marker = _marker(env, age=100)
    with marker.open("r") as handle:
        flock(handle, LOCK_EX)
        assert poll_client.get("/templates").status_code == 200
        env.api.get_metadata.assert_called_once()


def test_the_poll_says_done_once_nothing_runs_and_the_scheduler_is_idle(env):
    env.data.update({"RELOADING": True, "LAST_RELOAD": time() - 10})

    assert env.module.reloading_state() is False
    assert _stored(env)["RELOADING"] is False


def test_the_poll_keeps_waiting_while_the_scheduler_applies(env):
    env.api.get_metadata.return_value = {"custom_configs_changed": True}
    env.data.update({"RELOADING": True, "LAST_RELOAD": time() - 10})

    assert env.module.reloading_state() is True


def test_the_poll_gives_up_after_a_minute_without_a_task_and_says_so(env, monkeypatch):
    env.api.get_metadata.return_value = {"custom_configs_changed": True}
    env.data.update({"RELOADING": True, "LAST_RELOAD": time() - 61})
    flash = Mock()
    monkeypatch.setattr(env.module, "flash", flash)

    assert env.module.reloading_state() is False
    flash.assert_called_once()


# --------------------------------------------------------------------------------------------
# B-14: the "last seen" mark
# --------------------------------------------------------------------------------------------
def test_a_session_is_marked_seen_once_per_window(env):
    due = env.module.user_access_due

    assert due("s1", now=100.0) is True
    assert due("s1", now=101.0) is False
    assert due("s2", now=101.0) is True, "another session has its own window"
    assert due("s1", now=100.0 + env.module.USER_ACCESS_MARK_INTERVAL) is True


def test_the_seen_table_does_not_grow_without_bound(env):
    for number in range(5000):
        env.module.user_access_due(f"s{number}", now=float(number))

    assert len(env.module._user_access_marked_at) <= 2048 + 1


# --------------------------------------------------------------------------------------------
# B-03: /configs/new refuses what it already knows is invalid
# --------------------------------------------------------------------------------------------
@pytest.fixture
def configs_route():
    dependencies = _stubs(API_CLIENT=Mock(), BW_CONFIG=Mock(), CONFIG_TASKS_EXECUTOR=Mock(), DATA=Mock())
    name = "app.routes._save_path_configs_under_test"
    spec = importlib.util.spec_from_file_location(name, CONFIGS_PATH)
    module = importlib.util.module_from_spec(spec)
    dependencies[name] = module
    with patch.dict(sys.modules, dependencies):
        spec.loader.exec_module(module)
        yield module


@pytest.fixture
def post(configs_route, monkeypatch):
    module = configs_route
    module.API_CLIENT.readonly = False
    module.BW_CONFIG.get_config.return_value = {"SERVER_NAME": "app.example.com"}
    module.API_CLIENT.get_config_item.return_value = None
    monkeypatch.setattr(module, "is_readonly_request", lambda *_: False)
    monkeypatch.setattr(module, "verify_data_in_form", lambda **_kwargs: True)
    monkeypatch.setattr(module, "submit_config_task", Mock())
    render = Mock(return_value="rendered form")
    flash = Mock()
    monkeypatch.setattr(module, "render_template", render)
    monkeypatch.setattr(module, "flash", flash)
    app = Flask(__name__)
    app.secret_key = "test"  # nosec B105 - unit test
    app.add_url_rule("/loading", endpoint="loading", view_func=lambda: "loading")
    app.add_url_rule("/configs/<service>/<config_type>/<name>", endpoint="configs.configs_edit", view_func=lambda **_: "edit")

    def run(**form):
        form = {"service": "global", "type": "HTTP", "name": "b-http", "value": "# typed content", "is_draft": "no", **form}
        with app.test_request_context("/configs/new", method="POST", data=form):
            return module.configs_new.__wrapped__()

    run.module, run.render, run.flash = module, render, flash
    return run


def test_a_duplicate_name_is_refused_on_the_form_with_the_content_kept(post):
    post.module.API_CLIENT.get_config_item.return_value = {"name": "b-http"}

    response = post()

    assert response == "rendered form"
    post.module.submit_config_task.assert_not_called()
    message, category = post.flash.call_args.args[:2]
    assert "b-http" in message and "already exists" in message and category == "error"
    kwargs = post.render.call_args.kwargs
    assert kwargs["config_value"] == "# typed content"
    assert kwargs["name"] == "b-http" and kwargs["type"] == "HTTP" and kwargs["config_service"] == "global"


def test_a_duplicate_for_a_service_is_looked_up_in_that_service(post):
    post.module.API_CLIENT.get_config_item.return_value = {"name": "b-http"}

    post(service="app.example.com")

    assert post.module.API_CLIENT.get_config_item.call_args.args[:3] == ("app.example.com", "http", "b-http")
    assert "app.example.com" in post.flash.call_args.args[0]


def test_an_invalid_name_is_refused_on_the_form_with_the_content_kept(post):
    response = post(name="not a valid name!")

    assert response == "rendered form"
    post.module.submit_config_task.assert_not_called()
    assert post.render.call_args.kwargs["config_value"] == "# typed content"
    assert post.render.call_args.kwargs["name"] == "not a valid name!"


def test_an_unknown_service_is_refused_on_the_form_with_the_content_kept(post):
    post(service="nowhere.example.com")

    post.module.submit_config_task.assert_not_called()
    kwargs = post.render.call_args.kwargs
    assert kwargs["config_value"] == "# typed content" and kwargs["config_service"] == ""


def test_a_valid_new_config_is_still_queued(post):
    response = post()

    post.module.submit_config_task.assert_called_once()
    assert response.status_code == 302 and "/loading" in response.location
    post.flash.assert_not_called()


def test_a_failed_existence_check_does_not_block_the_create(post):
    post.module.API_CLIENT.get_config_item.side_effect = RuntimeError("API down")

    post()

    post.module.submit_config_task.assert_called_once()

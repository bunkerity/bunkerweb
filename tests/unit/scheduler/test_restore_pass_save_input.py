"""The save that follows the plugin restoration reflects the operator's current environment (BW-2535).

A stateless scheduler saves once before the files of its UI/PRO plugins are restored, keeps their stored
values (Database.save_config), snapshots the database with `get_config()`, restores the files and saves again
through `run_config_saver`. That second save used `snapshot | {k: v for k, v in environ.items() if k in snapshot}`:
a variable the operator removed meanwhile was read back from the snapshot and stored again, and a new one
(`PROPLUG_MULTI_2`) was dropped because its exact key was not in the snapshot.

The closure cannot be imported, so the tests run its input builder (`build_save_variables`) and then the real
`Configurator` and `Database` exactly as `gen/save_config.py` does.
"""

import importlib.util
import json
import logging
import runpy
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

_ROOT = Path(__file__).resolve().parents[3] / "src" / "common"
if str(_ROOT / "gen") not in sys.path:
    sys.path.append(str(_ROOT / "gen"))  # appended, never inserted: src/common/gen/main.py must not shadow another suite's main

import common_utils  # type: ignore  # noqa: E402
from Configurator import Configurator  # type: ignore  # noqa: E402
from env_file import format_env_lines  # type: ignore  # noqa: E402
from fixtures.engines import build_sqlite_uri, reset_schema  # noqa: E402
from fixtures.seed import session  # noqa: E402
from model import Global_values, Plugins, Services_settings  # noqa: E402
from test_healthcheck_loading import _MAIN_PATH, _sandboxed_mkdir  # noqa: E402

pytestmark = pytest.mark.multiengine


@pytest.fixture(scope="module")
def sched_main(tmp_path_factory):
    """The scheduler's ``main`` module, loaded under a private name (``src/common/gen`` ships a ``main.py`` too)."""
    sandbox = tmp_path_factory.mktemp("restore-pass-sandbox")
    spec = importlib.util.spec_from_file_location("bw_scheduler_main_restore_pass", _MAIN_PATH)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["bw_scheduler_main_restore_pass"] = module
    with patch.object(Path, "mkdir", _sandboxed_mkdir(sandbox, [])):
        spec.loader.exec_module(module)
    yield module
    sys.modules.pop("bw_scheduler_main_restore_pass", None)


_LOGGER = logging.getLogger("restore-pass")

_SETTING = {"default": "def", "help": "h", "regex": "^.*$", "type": "text", "label": "L"}
_MANIFEST = {
    "id": "proplug",
    "name": "Proplug",
    "description": "A plugin restored from the database",
    "version": "1.0",
    "stream": "no",
    "settings": {
        "PROPLUG_GLOBAL": {**_SETTING, "context": "global", "id": "proplug-global"},
        "PROPLUG_MS": {**_SETTING, "context": "multisite", "id": "proplug-ms"},
        "PROPLUG_OTHER": {**_SETTING, "context": "global", "id": "proplug-other"},
        "PROPLUG_MULTI": {**_SETTING, "context": "global", "id": "proplug-multi", "multiple": "multi"},
    },
}
_POD = {"PATH": "/usr/bin", "HOSTNAME": "pod-1", "MULTISITE": "yes", "SERVER_NAME": "app1.example.com"}
_FIRST_POD = _POD | {
    "PROPLUG_GLOBAL": "g-old",
    "app1.example.com_PROPLUG_MS": "ms-old",
    "PROPLUG_OTHER": "other-old",
    "PROPLUG_MULTI": "m0",
    "PROPLUG_MULTI_1": "m1",
}


@pytest.fixture
def plugin_dirs(tmp_path):
    external, pro = tmp_path / "plugins", tmp_path / "pro-plugins"
    external.mkdir()
    pro.mkdir()
    return external, pro


def _set_plugin_files(external, present):
    folder = external / "proplug"
    if present:
        folder.mkdir(exist_ok=True)
        (folder / "plugin.json").write_text(json.dumps(_MANIFEST))
    elif folder.exists():
        for child in folder.iterdir():
            child.unlink()
        folder.rmdir()


def _save(db, plugin_dirs, variables, *, first_run):
    """`gen/save_config.py` on an initialized database."""
    external, pro = plugin_dirs
    config = Configurator(str(_ROOT / "settings.json"), str(_ROOT / "core"), str(external), str(pro), dict(variables), _LOGGER)
    _, err = db.init_tables([config.get_settings(), config.get_plugins("core"), config.get_plugins("external"), config.get_plugins("pro")])
    assert not err, err
    saved = db.save_config(config.get_config(db, first_run=first_run), "scheduler", changed=False, explicit_keys=config.explicit_keys)
    assert not isinstance(saved, str), saved


def _restart(db, plugin_dirs, pod_env, build_save_variables):
    """A new stateless pod: nothing restored, first save, snapshot, files restored, the scheduler's second save."""
    _set_plugin_files(plugin_dirs[0], present=False)
    _save(db, plugin_dirs, pod_env, first_run=True)
    snapshot = db.get_config()
    _set_plugin_files(plugin_dirs[0], present=True)
    _save(db, plugin_dirs, build_save_variables(snapshot, pod_env, db.get_plugins()), first_run=False)


@pytest.fixture
def control_db(tmp_path, quiet_logger, _clean_env):
    """A second, independently seeded SQLite database: what a normal save does, with no restore pass behind it."""
    from Database import Database  # type: ignore

    folder = tmp_path / "control"
    folder.mkdir()
    uri = build_sqlite_uri(folder)
    reset_schema(uri)
    database = Database(quiet_logger, sqlalchemy_string=uri, log=False)
    try:
        yield database
    finally:
        database.close()


@pytest.fixture
def installed(db, plugin_dirs):
    """The plugin was uploaded through the UI (method "ui") and the first pod stored the operator's values."""
    _set_plugin_files(plugin_dirs[0], present=True)
    _save(db, plugin_dirs, _FIRST_POD, first_run=False)
    with session(db) as s:
        s.query(Plugins).filter_by(id="proplug").update({Plugins.method: "ui", Plugins.type: "ui"})
    return db


def _globals(db, setting_id):
    with session(db) as s:
        rows = s.query(Global_values).filter_by(setting_id=setting_id).all()
        return sorted((r.suffix, r.value, r.method) for r in rows)


def _services(db, setting_id):
    with session(db) as s:
        return sorted((r.service_id, r.value, r.method) for r in s.query(Services_settings).filter_by(setting_id=setting_id))


def test_unchanged_environment_is_stored_after_the_restore_pass(installed, plugin_dirs, sched_main):
    _restart(installed, plugin_dirs, _FIRST_POD, sched_main.build_save_variables)

    assert _globals(installed, "PROPLUG_GLOBAL") == [(0, "g-old", "scheduler")]
    assert _services(installed, "PROPLUG_MS") == [("app1.example.com", "ms-old", "scheduler")]
    assert _globals(installed, "PROPLUG_MULTI") == [(0, "m0", "scheduler"), (1, "m1", "scheduler")]


def test_variables_removed_while_the_files_were_absent_are_pruned(installed, plugin_dirs, sched_main):
    removed = {k: v for k, v in _FIRST_POD.items() if k not in ("PROPLUG_GLOBAL", "app1.example.com_PROPLUG_MS")}

    _restart(installed, plugin_dirs, removed, sched_main.build_save_variables)

    assert _globals(installed, "PROPLUG_GLOBAL") == []
    assert _services(installed, "PROPLUG_MS") == []
    assert _globals(installed, "PROPLUG_OTHER") == [(0, "other-old", "scheduler")]  # still set: kept


def test_new_variables_are_stored_including_suffixed_and_service_ones(installed, plugin_dirs, sched_main):
    added = _FIRST_POD | {"PROPLUG_MULTI_2": "m2", "PROPLUG_GLOBAL": "g-new"}

    _restart(installed, plugin_dirs, added, sched_main.build_save_variables)

    assert _globals(installed, "PROPLUG_MULTI") == [(0, "m0", "scheduler"), (1, "m1", "scheduler"), (2, "m2", "scheduler")]
    assert _globals(installed, "PROPLUG_GLOBAL") == [(0, "g-new", "scheduler")]


def test_a_service_variable_added_while_the_files_were_absent_is_stored(installed, plugin_dirs, sched_main):
    without = {k: v for k, v in _FIRST_POD.items() if k != "app1.example.com_PROPLUG_MS"}
    _restart(installed, plugin_dirs, without, sched_main.build_save_variables)
    assert _services(installed, "PROPLUG_MS") == []

    _restart(installed, plugin_dirs, _FIRST_POD | {"app1.example.com_PROPLUG_MS": "ms-new"}, sched_main.build_save_variables)

    assert _services(installed, "PROPLUG_MS") == [("app1.example.com", "ms-new", "scheduler")]


def test_values_owned_by_other_methods_are_not_touched(installed, plugin_dirs, sched_main):
    with session(installed) as s:
        s.query(Global_values).filter_by(setting_id="PROPLUG_OTHER").update({Global_values.method: "ui", Global_values.value: "from-the-ui"})
    without = {k: v for k, v in _FIRST_POD.items() if k != "PROPLUG_OTHER"}

    _restart(installed, plugin_dirs, without, sched_main.build_save_variables)

    assert _globals(installed, "PROPLUG_OTHER") == [(0, "from-the-ui", "ui")]


def _manifest_plugin(plugin_id, method, **settings):
    """A plugin as `Database.get_plugins()` returns it: `settings` maps a setting id to its definition (`multiple` only when set)."""
    return {
        "id": plugin_id,
        "method": method,
        "settings": {setting_id: ({"multiple": multiple} if multiple else {}) for setting_id, multiple in settings.items()},
    }


# A core plugin (method "manual", never restored) and a UI/PRO one whose files the first save did not find. `PROXY_CACHE_VALID` (core)
# ends with `CACHE_VALID` (PRO): both names exist in real manifests.
_PLUGINS = [
    _manifest_plugin("core", "manual", PROXY_CACHE_VALID=None, SERVER_NAME=None, MULTISITE=None, REVERSE_PROXY_HOST="reverse-proxy"),
    _manifest_plugin("pro", "ui", CACHE_VALID=None, PRO_PLAIN=None, PRO_MULTI="pro-multi", PRO_X="pro-x", PRO_X_1=None),
]
_SERVICE = {"MULTISITE": "yes", "SERVER_NAME": "app.example"}


def test_environment_only_keys_and_custom_confs_stay_out_of_the_save_input(sched_main):
    snapshot = {"MULTISITE": "yes", "PRO_PLAIN": "stale"}
    environ = {"PATH": "/usr/bin", "MULTISITE": "no", "PRO_MULTI_2": "m2", "CUSTOM_CONF_HTTP_x": "y"}

    built = sched_main.build_save_variables(snapshot, environ, _PLUGINS)

    assert built == {"MULTISITE": "no", "PRO_MULTI_2": "m2"}


def test_a_core_setting_ending_with_a_restored_setting_id_stays_in_the_snapshot(sched_main):
    """PRO `CACHE_VALID` must not swallow core `PROXY_CACHE_VALID`: global, and prefixed by a service the configuration has."""
    snapshot = _SERVICE | {"PROXY_CACHE_VALID": "10m", "app.example_PROXY_CACHE_VALID": "1h"}

    built = sched_main.build_save_variables(snapshot, dict(_SERVICE), _PLUGINS)

    assert built == snapshot


def test_a_numeric_suffix_on_a_setting_that_is_not_multiple_is_not_matched(sched_main):
    snapshot = {"CACHE_VALID_1": "stale"}

    assert sched_main.build_save_variables(snapshot, {}, _PLUGINS) == snapshot  # not the plugin's: the snapshot value stays
    assert sched_main.build_save_variables({}, {"CACHE_VALID_1": "from-env"}, _PLUGINS) == {}  # and the environment alone does not add it


def test_a_multiple_setting_with_a_suffix_is_matched_global_and_service_prefixed(sched_main):
    snapshot = _SERVICE | {"PRO_MULTI": "stale", "PRO_MULTI_1": "stale", "app.example_PRO_MULTI_1": "stale", "PROXY_CACHE_VALID": "1h"}
    environ = _SERVICE | {"PRO_MULTI_2": "m2", "app.example_PRO_MULTI_2": "m2", "app.example_PRO_PLAIN": "p"}

    built = sched_main.build_save_variables(snapshot, environ, _PLUGINS)

    assert built == _SERVICE | {"PRO_MULTI_2": "m2", "app.example_PRO_MULTI_2": "m2", "app.example_PRO_PLAIN": "p", "PROXY_CACHE_VALID": "1h"}


def test_a_key_with_an_unknown_service_prefix_is_not_matched(sched_main):
    snapshot = _SERVICE | {"other_PRO_PLAIN": "stale", "other_PRO_MULTI_1": "stale"}
    environ = _SERVICE | {"other_PRO_PLAIN": "from-env", "ghost_PRO_PLAIN": "x"}

    built = sched_main.build_save_variables(snapshot, environ, _PLUGINS)

    # the snapshot keys stay (old merge: the environment overrides a key the snapshot holds), `ghost_` is in neither
    assert built == _SERVICE | {"other_PRO_PLAIN": "from-env", "other_PRO_MULTI_1": "stale"}


def test_a_known_service_prefix_is_matched_even_with_underscores_in_the_server_name(sched_main):
    snapshot = {"MULTISITE": "yes", "SERVER_NAME": "my_app my", "my_app_PRO_PLAIN": "stale", "my_PRO_PLAIN": "stale"}
    environ = {"MULTISITE": "yes", "SERVER_NAME": "my_app my"}

    assert sched_main.build_save_variables(snapshot, environ, _PLUGINS) == {"MULTISITE": "yes", "SERVER_NAME": "my_app my"}


def test_a_service_prefix_from_the_environment_alone_is_recognized(sched_main):
    """The snapshot's `SERVER_NAME` is not the only list: a service the environment names is one the Configurator knows."""
    built = sched_main.build_save_variables({"MULTISITE": "yes"}, _SERVICE | {"app.example_PRO_PLAIN": "p"}, _PLUGINS)

    assert built == {"MULTISITE": "yes", "app.example_PRO_PLAIN": "p"}  # `SERVER_NAME` is no restored setting and not in the snapshot: out


def test_an_ambiguous_key_is_not_the_restored_plugins(sched_main):
    """A key read as a core and a restored setting keeps the old merge (a service named like a setting prefix); one read as restored settings only is theirs."""
    # service `PROXY` + PRO `CACHE_VALID` reads `PROXY_CACHE_VALID` as the service's setting; the core setting reads it the other way
    snapshot = {"MULTISITE": "yes", "SERVER_NAME": "PROXY", "PROXY_CACHE_VALID": "1h"}
    assert sched_main.build_save_variables(snapshot, {"MULTISITE": "yes", "SERVER_NAME": "PROXY"}, _PLUGINS) == snapshot

    # `PRO_X_1` is a setting of its own and also member 1 of multiple `PRO_X`
    # both readings are restored settings: the key is the restored plugins' whatever the reading, so only the environment can set it
    assert sched_main.build_save_variables({"PRO_X_1": "stale"}, {}, _PLUGINS) == {}
    assert sched_main.build_save_variables({"PRO_X_1": "stale"}, {"PRO_X_1": "from-env"}, _PLUGINS) == {"PRO_X_1": "from-env"}
    # `PRO_X_2` has one reading only
    assert sched_main.build_save_variables({"PRO_X_2": "stale"}, {}, _PLUGINS) == {}


@pytest.fixture
def two_readings_manifest(monkeypatch):
    """`PROPLUG_MULTI_1` is a setting of its own and also member 1 of multiple `PROPLUG_MULTI`: both readings belong to the restored plugin."""
    monkeypatch.setitem(_MANIFEST["settings"], "PROPLUG_MULTI_1", {**_SETTING, "context": "global", "id": "proplug-multi-1"})


def test_a_key_with_two_restored_readings_ends_as_after_a_normal_save(two_readings_manifest, installed, plugin_dirs, control_db, sched_main):
    """Removing the variable resets the stored values to the declared default on a normal save, not the value the snapshot kept."""
    pod = {k: v for k, v in _FIRST_POD.items() if k != "PROPLUG_MULTI_1"}

    def outcome(database):
        return (_globals(database, "PROPLUG_MULTI"), _globals(database, "PROPLUG_MULTI_1"))

    # control: an independently seeded database, same starting state, the plugin files present throughout, a normal save from the environment
    _set_plugin_files(plugin_dirs[0], present=True)
    _save(control_db, plugin_dirs, _FIRST_POD, first_run=False)
    with session(control_db) as s:
        s.query(Plugins).filter_by(id="proplug").update({Plugins.method: "ui", Plugins.type: "ui"})
    _save(control_db, plugin_dirs, pod, first_run=False)

    _restart(installed, plugin_dirs, pod, sched_main.build_save_variables)

    assert outcome(control_db) == outcome(installed)
    assert "m1" not in [value for rows in outcome(installed) for _, value, _ in rows]


def test_a_ui_value_for_a_setting_the_environment_also_sets_ends_as_after_a_normal_save(installed, plugin_dirs, control_db, sched_main):
    """The environment sets `PROPLUG_OTHER`, the UI owns a different value: a normal save lets the environment's value win (owner `scheduler`)."""
    pod = _FIRST_POD | {"PROPLUG_OTHER": "from-env"}

    def seed(database):
        with session(database) as s:
            s.query(Global_values).filter_by(setting_id="PROPLUG_OTHER").update({Global_values.method: "ui", Global_values.value: "from-the-ui"})

    def outcome(database):
        return (_globals(database, "PROPLUG_OTHER"), _globals(database, "PROPLUG_GLOBAL"), _services(database, "PROPLUG_MS"))

    # control: an independently seeded database, same starting state, the plugin files present throughout, a normal save from the environment
    _set_plugin_files(plugin_dirs[0], present=True)
    _save(control_db, plugin_dirs, _FIRST_POD, first_run=False)
    with session(control_db) as s:
        s.query(Plugins).filter_by(id="proplug").update({Plugins.method: "ui", Plugins.type: "ui"})
    seed(control_db)
    _save(control_db, plugin_dirs, pod, first_run=False)

    seed(installed)
    _restart(installed, plugin_dirs, pod, sched_main.build_save_variables)

    expected = ([(0, "from-env", "scheduler")], [(0, "g-old", "scheduler")], [("app1.example.com", "ms-old", "scheduler")])
    assert outcome(control_db) == expected  # what a normal save does on the current code
    assert outcome(installed) == expected


# Services created by the autoconf controller (Kubernetes): the scheduler's own environment names no service.
_K8S_POD = {"PATH": "/usr/bin", "HOSTNAME": "pod-1", "MULTISITE": "yes", "SERVER_NAME": "", "PROPLUG_GLOBAL": "g-old", "PROPLUG_MS": "g-ms"}
_AUTOCONF_SERVICES = {
    "SERVER_NAME": "app1 app2 app3",
    "MULTISITE": "yes",
    "app1_SERVER_NAME": "app1",  # the controller sends every service's own SERVER_NAME
    "app2_SERVER_NAME": "app2",
    "app3_SERVER_NAME": "app3",
    "app1_PROPLUG_MS": "g-ms",  # an annotation equal to the global
    "app3_PROPLUG_MS": "svc3",
}


def _install_with_autoconf_services(db, plugin_dirs, pod):
    """The plugin was uploaded through the UI, the scheduler stored its environment, then the controller created three services."""
    _set_plugin_files(plugin_dirs[0], present=True)
    _save(db, plugin_dirs, pod, first_run=False)
    with session(db) as s:
        s.query(Plugins).filter_by(id="proplug").update({Plugins.method: "ui", Plugins.type: "ui"})
    saved = db.save_config(_AUTOCONF_SERVICES, "autoconf", changed=False)
    assert not isinstance(saved, str), saved
    return db


@pytest.fixture
def autoconf_installed(db, plugin_dirs):
    return _install_with_autoconf_services(db, plugin_dirs, _K8S_POD)


def _effective(db, setting_id):
    config = db.get_config()
    return {service: config[f"{service}_{setting_id}"] for service in ("app1", "app2", "app3")}


def test_services_without_their_own_value_still_inherit_the_global_after_the_restore_pass(autoconf_installed, plugin_dirs, sched_main):
    before = _services(autoconf_installed, "PROPLUG_MS")
    assert before == [("app1", "g-ms", "autoconf"), ("app3", "svc3", "autoconf")] or before == [("app3", "svc3", "autoconf")]
    assert _effective(autoconf_installed, "PROPLUG_MS") == {"app1": "g-ms", "app2": "g-ms", "app3": "svc3"}

    _restart(autoconf_installed, plugin_dirs, _K8S_POD, sched_main.build_save_variables)

    assert _services(autoconf_installed, "PROPLUG_MS") == before  # no `scheduler` row, no method change
    assert _effective(autoconf_installed, "PROPLUG_MS") == {"app1": "g-ms", "app2": "g-ms", "app3": "svc3"}


def test_service_rows_owned_by_autoconf_ui_and_api_keep_value_and_method_after_the_restore_pass(autoconf_installed, plugin_dirs, sched_main):
    saved = autoconf_installed.save_config({**_AUTOCONF_SERVICES, "app2_PROPLUG_MS": "svc2"}, "autoconf", changed=False)
    assert not isinstance(saved, str), saved
    with session(autoconf_installed) as s:
        s.query(Services_settings).filter_by(service_id="app3", setting_id="PROPLUG_MS").update({Services_settings.method: "ui"})
        s.query(Services_settings).filter_by(service_id="app2", setting_id="PROPLUG_MS").update({Services_settings.method: "api"})
    before = _services(autoconf_installed, "PROPLUG_MS")
    assert ("app2", "svc2", "api") in before and ("app3", "svc3", "ui") in before

    _restart(autoconf_installed, plugin_dirs, _K8S_POD, sched_main.build_save_variables)

    assert _services(autoconf_installed, "PROPLUG_MS") == before


def test_the_restore_pass_ends_as_a_normal_save_for_autoconf_services(autoconf_installed, plugin_dirs, control_db, sched_main):
    def outcome(database):
        return (_services(database, "PROPLUG_MS"), _globals(database, "PROPLUG_MS"), _globals(database, "PROPLUG_GLOBAL"))

    # control: an independently seeded database, same starting state, the plugin files present throughout, a normal save from the environment
    _install_with_autoconf_services(control_db, plugin_dirs, _K8S_POD)
    _save(control_db, plugin_dirs, _K8S_POD, first_run=False)

    _restart(autoconf_installed, plugin_dirs, _K8S_POD, sched_main.build_save_variables)

    expected = ([("app3", "svc3", "autoconf")], [(0, "g-ms", "scheduler")], [(0, "g-old", "scheduler")])
    assert outcome(control_db) == expected  # what a normal save does on the current code
    assert outcome(autoconf_installed) == expected


@pytest.mark.parametrize("stored_global", [None, "g-ms"], ids=["global-added-while-the-files-were-absent", "global-changed-while-the-files-were-absent"])
def test_a_global_set_while_the_files_were_absent_is_inherited_by_the_services_without_a_row(db, plugin_dirs, sched_main, stored_global):
    first_pod = {k: v for k, v in _K8S_POD.items() if k != "PROPLUG_MS"} | ({"PROPLUG_MS": stored_global} if stored_global else {})
    _install_with_autoconf_services(db, plugin_dirs, first_pod)
    rows_before = _services(db, "PROPLUG_MS")
    assert all(method == "autoconf" for _, _, method in rows_before)

    _restart(db, plugin_dirs, _K8S_POD | {"PROPLUG_MS": "g-new"}, sched_main.build_save_variables)

    assert _services(db, "PROPLUG_MS") == rows_before  # no `scheduler` row holding the old or default value, no method change
    assert _globals(db, "PROPLUG_MS") == [(0, "g-new", "scheduler")]
    own = {service: value for service, value, _ in rows_before}
    assert _effective(db, "PROPLUG_MS") == {service: own.get(service, "g-new") for service in ("app1", "app2", "app3")}
    assert "app2" not in own and "app3" in own


_TEMPLATED_ENV = {
    "PATH": "/usr/bin",
    "MULTISITE": "yes",
    "SERVER_NAME": "app1.test app2.test",
    "USE_TEMPLATE": "tpl",
    "app1.test_MAX_CLIENT_SIZE": "100m",  # equal to the template's value
    "PROPLUG_GLOBAL": "g",  # ignored until the plugin files are restored
    "app1.test_PROPLUG_MS": "def",
}


@pytest.fixture
def run_saver(db, plugin_dirs, tmp_path, monkeypatch):
    """The real `gen/save_config.py`, on a variables file and with the environment the scheduler gives it."""
    monkeypatch.setattr(common_utils, "get_version", lambda: "1.7.0")
    monkeypatch.setattr(common_utils, "get_integration", lambda: "Docker")
    monkeypatch.setattr(sys, "path", list(sys.path))
    monkeypatch.setenv("DATABASE_URI", db.database_uri)

    def run(variables, declared=None):
        path = tmp_path / "variables.env"
        path.write_text(format_env_lines(variables))
        if declared is None:
            monkeypatch.delenv("SAVE_CONFIG_DECLARED_KEYS", raising=False)
        else:
            monkeypatch.setenv("SAVE_CONFIG_DECLARED_KEYS", " ".join(declared))
        dirs = ["--core", str(_ROOT / "core"), "--plugins", str(plugin_dirs[0]), "--pro-plugins", str(plugin_dirs[1])]
        monkeypatch.setattr(sys, "argv", ["save_config.py", "--settings", str(_ROOT / "settings.json"), *dirs, "--variables", str(path)])
        runpy.run_path(str(_ROOT / "gen" / "save_config.py"), run_name="__main__")

    return run


def _snapshot(db):
    """What `run_config_saver` reads back: `get_config()`, with the scheduler's own database URI."""
    return db.get_config() | {"DATABASE_URI": db.database_uri}


def _service_rows(db):
    with session(db) as s:
        return sorted(
            (r.service_id, r.setting_id, r.value) for r in s.query(Services_settings) if r.setting_id != "SERVER_NAME" and r.service_id != "default-server"
        )


def test_the_replayed_snapshot_declares_only_what_the_environment_holds(db, plugin_dirs, run_saver, sched_main):
    _set_plugin_files(plugin_dirs[0], present=True)
    run_saver({k: v for k, v in _TEMPLATED_ENV.items() if "PROPLUG" not in k})  # the plugin reaches the database
    with session(db) as s:
        s.query(Plugins).filter_by(id="proplug").update({Plugins.method: "ui", Plugins.type: "ui"})
    _set_plugin_files(plugin_dirs[0], present=False)
    run_saver(_TEMPLATED_ENV)  # a new pod: the plugin files are not restored yet, its variables are ignored
    assert db.create_template("tpl", name="tpl", settings={"MAX_CLIENT_SIZE": "100m"}, steps=[{"title": "S", "settings": ["MAX_CLIENT_SIZE"]}]) == ""
    run_saver(_TEMPLATED_ENV)
    declared = [("app1.test", "MAX_CLIENT_SIZE", "100m")]
    assert _service_rows(db) == declared

    snapshot = _snapshot(db)
    _set_plugin_files(plugin_dirs[0], present=True)
    replay = sched_main.build_save_variables(snapshot, _TEMPLATED_ENV, db.get_plugins())
    run_saver(replay, declared=_TEMPLATED_ENV)

    # no inherited value and no template selection is pinned on a service; the plugin's variables are picked up
    assert _service_rows(db) == declared + [("app1.test", "PROPLUG_MS", "def")]
    assert _globals(db, "PROPLUG_GLOBAL") == [(0, "g", "scheduler")]


@pytest.mark.parametrize("replayed", [True, False], ids=["next-replay", "next-normal-save"])
def test_the_next_save_removes_the_template_rows_an_earlier_replay_stored(db, plugin_dirs, run_saver, sched_main, replayed):
    run_saver(_TEMPLATED_ENV)
    assert db.create_template("tpl", name="tpl", settings={"MAX_CLIENT_SIZE": "100m"}, steps=[{"title": "S", "settings": ["MAX_CLIENT_SIZE"]}]) == ""
    run_saver(_TEMPLATED_ENV)
    with session(db) as s:
        for service in ("app1.test", "app2.test"):
            s.add(Services_settings(service_id=service, setting_id="USE_TEMPLATE", value="tpl", suffix=0, method="scheduler"))

    if replayed:
        run_saver(sched_main.build_save_variables(_snapshot(db), _TEMPLATED_ENV, db.get_plugins()), declared=_TEMPLATED_ENV)
    else:
        run_saver(_TEMPLATED_ENV)

    assert _service_rows(db) == [("app1.test", "MAX_CLIENT_SIZE", "100m")]


_HOST = "app1.test_REVERSE_PROXY_HOST"


def _replay(db, run_saver, build_save_variables, env):
    run_saver(build_save_variables(_snapshot(db), env, db.get_plugins()), declared=env)


def _host_rows(db):
    with session(db) as s:
        service = sorted(
            (r.service_id, r.suffix, r.value) for r in s.query(Services_settings).filter_by(setting_id="REVERSE_PROXY_HOST") if r.service_id != "default-server"
        )
    return service, _globals(db, "REVERSE_PROXY_HOST")


def _install_templated(db, run_saver, env):
    """The template exists and selects globally, so every service is under its contract."""
    run_saver(env)
    assert db.create_template("tpl", name="tpl", settings={"MAX_CLIENT_SIZE": "100m"}, steps=[{"title": "S", "settings": ["MAX_CLIENT_SIZE"]}]) == ""
    run_saver(env)


@pytest.mark.parametrize("templated", [True, False], ids=["template", "no-template"])
@pytest.mark.parametrize(
    "declared, stored",
    [
        ({_HOST + "_0": "http://zero"}, ([("app1.test", 0, "http://zero")], [])),
        ({_HOST: "http://base", _HOST + "_0": "http://zero"}, ([("app1.test", 0, "http://zero")], [])),
        ({_HOST + "_0": "http://zero", _HOST: "http://base"}, ([("app1.test", 0, "http://zero")], [])),
        ({_HOST + "_1": "http://one"}, ([("app1.test", 1, "http://one")], [])),
        ({"REVERSE_PROXY_HOST_0": "http://zero"}, ([], [(0, "http://zero", "scheduler")])),
        ({"REVERSE_PROXY_HOST": "http://base", "REVERSE_PROXY_HOST_0": "http://zero"}, ([], [(0, "http://zero", "scheduler")])),
        ({_HOST: "http://zero", _HOST + "_0": "http://zero"}, ([("app1.test", 0, "http://zero")], [])),
        (
            {"REVERSE_PROXY_HOST": "http://base", "REVERSE_PROXY_HOST_0": "http://zero", _HOST: "http://base"},
            ([("app1.test", 0, "http://base")], [(0, "http://zero", "scheduler")]),
        ),
    ],
    ids=["zero-alone", "base-then-zero", "zero-then-base", "suffix-one", "global-zero", "global-both", "equal", "service-equals-the-replaced-global"],
)
def test_a_value_declared_with_a_suffix_survives_the_replay_until_it_is_removed(db, run_saver, sched_main, templated, declared, stored):
    base = {k: v for k, v in _TEMPLATED_ENV.items() if "PROPLUG" not in k and (templated or k != "USE_TEMPLATE")}
    env = base | declared
    if templated:
        _install_templated(db, run_saver, env)
    else:
        run_saver(env)
    assert _host_rows(db) == stored  # what the normal save stores

    _replay(db, run_saver, sched_main.build_save_variables, env)
    assert _host_rows(db) == stored

    # the operator removes it: a new pod's normal save drops it, and the replay that follows does not bring it back
    run_saver(base)
    assert _host_rows(db) == ([], [])
    _replay(db, run_saver, sched_main.build_save_variables, base)
    assert _host_rows(db) == ([], [])


@pytest.mark.parametrize("key", [_HOST, "REVERSE_PROXY_HOST"], ids=["service", "global"])
def test_the_replay_alone_prunes_a_suffixed_value_no_longer_declared(db, run_saver, sched_main, key):
    base = {k: v for k, v in _TEMPLATED_ENV.items() if "PROPLUG" not in k}
    _install_templated(db, run_saver, base | {key + "_0": "http://zero"})

    _replay(db, run_saver, sched_main.build_save_variables, base)

    # a global value stays until the normal save of the next pod, like one declared without suffix: the snapshot holds it
    assert _host_rows(db) == ([], [] if key == _HOST else [(0, "http://zero", "scheduler")])


@pytest.mark.parametrize("prefix", ["app1.test_", ""], ids=["service", "global"])
def test_the_base_form_takes_over_when_the_zero_form_is_removed(db, run_saver, sched_main, prefix):
    base = {k: v for k, v in _TEMPLATED_ENV.items() if "PROPLUG" not in k and k != "USE_TEMPLATE"}
    plain = base | {prefix + "REVERSE_PROXY_HOST": "http://base"}
    run_saver(plain | {prefix + "REVERSE_PROXY_HOST_0": "http://zero"})
    expected = ([("app1.test", 0, "http://base")], []) if prefix else ([], [(0, "http://base", "scheduler")])

    run_saver(plain)
    assert _host_rows(db) == expected
    _replay(db, run_saver, sched_main.build_save_variables, plain)
    assert _host_rows(db) == expected


_TIMEOUT = "REVERSE_PROXY_CONNECT_TIMEOUT"


@pytest.mark.parametrize("templated", [True, False], ids=["template", "no-template"])
@pytest.mark.parametrize("prefix", ["app1.test_", ""], ids=["service", "global"])
def test_an_invalid_zero_form_leaves_the_valid_base_value(db, run_saver, sched_main, templated, prefix):
    env = {k: v for k, v in _TEMPLATED_ENV.items() if "PROPLUG" not in k and (templated or k != "USE_TEMPLATE")}
    env |= {prefix + _TIMEOUT: "30s", prefix + _TIMEOUT + "_0": "junk"}
    if templated:
        _install_templated(db, run_saver, env)
    else:
        run_saver(env)
    expected = ([("app1.test", "30s", "scheduler")], []) if prefix else ([], [(0, "30s", "scheduler")])
    assert (_services(db, _TIMEOUT), _globals(db, _TIMEOUT)) == expected

    _replay(db, run_saver, sched_main.build_save_variables, env)
    assert (_services(db, _TIMEOUT), _globals(db, _TIMEOUT)) == expected


def test_a_partial_save_of_the_zero_form_replaces_the_stored_value(db, run_saver):
    run_saver({"MULTISITE": "yes", "SERVER_NAME": "app1.test"})
    assert db.save_config({"REVERSE_PROXY_HOST": "http://base"}, "api", partial=True, skip_service_management=True) == {"reverseproxy"}

    saved = db.save_config({"REVERSE_PROXY_HOST_0": "http://zero"}, "api", partial=True, skip_service_management=True)

    assert saved == {"reverseproxy"}
    assert _globals(db, "REVERSE_PROXY_HOST") == [(0, "http://zero", "api")]


@pytest.mark.parametrize("method", ["scheduler", "autoconf"])
@pytest.mark.parametrize("multisite", ["yes", "no"])
def test_both_forms_of_a_declaration_save_as_the_zero_form(db, run_saver, multisite, method):
    run_saver({"MULTISITE": multisite, "SERVER_NAME": "app1.test"})
    prefix = "app1.test_" if multisite == "yes" else ""
    both = {"MULTISITE": multisite, "SERVER_NAME": "app1.test", prefix + "REVERSE_PROXY_HOST": "http://base", prefix + "REVERSE_PROXY_HOST_0": "http://zero"}

    for _ in range(2):  # insert, then update of the stored row
        saved = db.save_config(both, method, changed=False, explicit_keys=set(both))
        assert not isinstance(saved, str), saved
        service, globals_ = _host_rows(db)
        assert [row[-1] if multisite == "yes" else row[1] for row in service or globals_] == ["http://zero"]


def test_a_zero_suffixed_environment_variable_of_a_plain_setting_replaces_nothing(sched_main):
    snapshot = _SERVICE | {"PRO_PLAIN": "p", "app.example_PRO_PLAIN": "p"}
    environ = _SERVICE | {"MULTISITE_0": "no", "app.example_SERVER_NAME_0": "x", "PRO_PLAIN_0": "junk"}

    built = sched_main.build_save_variables(snapshot, environ, _PLUGINS)

    assert (built["MULTISITE"], built.get("SERVER_NAME"), "MULTISITE_0" in built) == ("yes", "app.example", False)

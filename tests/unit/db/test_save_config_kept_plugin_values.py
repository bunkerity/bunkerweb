"""Values the scheduler stored for a plugin survive a first save that runs before the plugin's files are restored (BW-2535).

The first config save of a scheduler pod with empty plugin directories (Kubernetes) knows only the
settings of the plugins on disk. `Configurator` drops every variable of the others as unknown, so
the saved config lacks their keys and `Database.save_config` read that as "the operator removed
them" and deleted the scheduler-owned global and service values of those settings. The plugin row
and its settings stay (#4107), so the definitions come back with the files and the values do not:
an extra environment variable of a PRO plugin (`scheduler.extraEnvs`) was gone until someone
re-set it.
"""

import json
import logging
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3] / "src" / "common"
if str(_ROOT / "gen") not in sys.path:
    sys.path.append(str(_ROOT / "gen"))  # appended, never inserted: this directory must not shadow the modules other suites import

from Configurator import Configurator  # type: ignore  # noqa: E402
from fixtures.seed import session  # noqa: E402
from model import Global_values, Jobs, Plugins, Services_settings  # noqa: E402

pytestmark = pytest.mark.multiengine

_LOGGER = logging.getLogger("kept-plugin-values")

_MANIFEST = {
    "id": "proplug",
    "name": "Proplug",
    "description": "A plugin restored from the database",
    "version": "1.0",
    "stream": "no",
    "settings": {
        "PROPLUG_GLOBAL": {"context": "global", "default": "def", "id": "proplug-global", "label": "G", "help": "h", "regex": "^.*$", "type": "text"},
        "PROPLUG_MS": {"context": "multisite", "default": "msdef", "id": "proplug-ms", "label": "M", "help": "h", "regex": "^.*$", "type": "text"},
    },
    "jobs": [{"name": "proplug-job", "file": "proplug-job.py", "every": "day", "reload": False}],
}

_VARIABLES = {
    "MULTISITE": "yes",
    "SERVER_NAME": "app1.example.com",
    "PROPLUG_GLOBAL": "from-extra-envs",
    "app1.example.com_PROPLUG_MS": "from-env",
}


@pytest.fixture
def plugin_dirs(tmp_path):
    external, pro = tmp_path / "plugins", tmp_path / "pro-plugins"
    external.mkdir()
    pro.mkdir()
    return external, pro


def _restore_plugin_files(external):
    # What the scheduler does once it extracts the plugin archives from the database.
    (external / "proplug").mkdir(exist_ok=True)
    (external / "proplug" / "plugin.json").write_text(json.dumps(_MANIFEST))
    (external / "proplug" / "proplug-job.py").write_text("")


def _save(db, plugin_dirs, *, first_run=True):
    """What `gen/save_config.py` does on an initialized database: init_tables, then the scheduler-method config save."""
    external, pro = plugin_dirs
    config = Configurator(str(_ROOT / "settings.json"), str(_ROOT / "core"), str(external), str(pro), dict(_VARIABLES), _LOGGER)
    ok, err = db.init_tables([config.get_settings(), config.get_plugins("core"), config.get_plugins("external"), config.get_plugins("pro")])
    assert not err, err
    saved = db.save_config(config.get_config(db, first_run=first_run), "scheduler", changed=False, explicit_keys=config.explicit_keys)
    assert not isinstance(saved, str), saved
    return config


def _rows(db):
    with session(db) as s:
        return {
            "plugin": s.query(Plugins).filter_by(id="proplug").count(),
            "job": s.query(Jobs).filter_by(plugin_id="proplug").count(),
            "global_value": [(r.value, r.method) for r in s.query(Global_values).filter_by(setting_id="PROPLUG_GLOBAL")],
            "service_value": [(r.service_id, r.value, r.method) for r in s.query(Services_settings).filter_by(setting_id="PROPLUG_MS")],
        }


def _install_through_the_ui(db, plugin_dirs):
    """The plugin reached the database by an upload (method "ui"), not from a directory the scheduler owns."""
    _restore_plugin_files(plugin_dirs[0])
    _save(db, plugin_dirs, first_run=False)  # first install: the plugin row, then the environment values
    with session(db) as s:
        s.query(Plugins).filter_by(id="proplug").update({Plugins.method: "ui", Plugins.type: "ui"})
    return _rows(db)


EXPECTED = {
    "plugin": 1,
    "job": 1,
    "global_value": [("from-extra-envs", "scheduler")],
    "service_value": [("app1.example.com", "from-env", "scheduler")],
}


def test_scheduler_values_of_a_plugin_survive_a_first_save_without_its_files(db, plugin_dirs):
    assert _install_through_the_ui(db, plugin_dirs) == EXPECTED

    for stale in plugin_dirs[0].glob("proplug"):  # the new pod: nothing restored yet
        for child in stale.iterdir():
            child.unlink()
        stale.rmdir()
    _save(db, plugin_dirs)

    assert _rows(db) == EXPECTED


def test_environment_value_is_stored_again_once_the_plugin_files_are_back(db, plugin_dirs):
    # The value is gone from the database (a pod that started before the fix, or a first install without the plugin): the restore pass stores it.
    _save(db, plugin_dirs)  # no plugin yet: the variable is unknown and ignored
    assert _rows(db)["global_value"] == []
    _restore_plugin_files(plugin_dirs[0])
    _save(db, plugin_dirs, first_run=False)
    assert _rows(db)["global_value"] == [("from-extra-envs", "scheduler")]


def test_snapshot_the_restore_pass_filters_the_environment_on_still_holds_the_plugin_keys(db, plugin_dirs):
    # scheduler/main.py run_config_saver() merges the get_config() snapshot taken after the first save with the environment. Precondition
    # of that merge: the snapshot still holds the keys of the plugin. The restore-pass input itself is tested in
    # tests/unit/scheduler/test_restore_pass_save_input.py.
    _install_through_the_ui(db, plugin_dirs)
    for child in (plugin_dirs[0] / "proplug").iterdir():
        child.unlink()
    (plugin_dirs[0] / "proplug").rmdir()
    _save(db, plugin_dirs)

    env = db.get_config()

    assert "PROPLUG_GLOBAL" in env
    assert env["PROPLUG_GLOBAL"] == "from-extra-envs"


def test_removed_environment_variable_is_still_deleted_while_the_plugin_is_present(db, plugin_dirs):
    # The guard must not turn a deliberate removal into a no-op: with the plugin on disk the key is known, so it is default-filled and pruned.
    _install_through_the_ui(db, plugin_dirs)
    external, pro = plugin_dirs
    variables = {k: v for k, v in _VARIABLES.items() if k not in ("PROPLUG_GLOBAL", "app1.example.com_PROPLUG_MS")}
    config = Configurator(str(_ROOT / "settings.json"), str(_ROOT / "core"), str(external), str(pro), variables, _LOGGER)
    db.init_tables([config.get_settings(), config.get_plugins("core"), config.get_plugins("external"), config.get_plugins("pro")])
    saved = db.save_config(config.get_config(db), "scheduler", changed=False, explicit_keys=config.explicit_keys)
    assert not isinstance(saved, str), saved

    after = _rows(db)
    assert after["global_value"] == [] and after["service_value"] == []
    assert after["plugin"] == 1 and after["job"] == 1

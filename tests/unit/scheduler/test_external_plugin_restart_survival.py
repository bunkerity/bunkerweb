"""Regression test for external plugin and per-service settings surviving a scheduler restart (#4218)."""

import json
import logging
from pathlib import Path
from tarfile import open as tar_open

import pytest

from Configurator import Configurator  # type: ignore
from common_utils import bytes_hash, create_plugin_tar_gz, safe_tar_extractall  # type: ignore
from fixtures.seed import add_service_setting, seed_minimal, session  # type: ignore
from model import Plugins, Services_settings  # type: ignore

pytestmark = pytest.mark.multiengine

_ROOT = Path(__file__).resolve().parents[3] / "src" / "common"
_LOGGER = logging.getLogger("external-plugin-restart")

_MANIFEST = {
    "id": "extplug",
    "name": "Extplug",
    "description": "External plugin",
    "version": "1.0",
    "stream": "no",
    "settings": {
        "EXTPLUG_ENABLED": {
            "id": "extplug-enabled",
            "context": "multisite",
            "default": "no",
            "help": "Enable extplug",
            "regex": "^(yes|no)$",
            "type": "check",
            "label": "Enable Extplug",
        }
    },
}

_POD_ENV = {
    "PATH": "/usr/bin",
    "HOSTNAME": "pod-1",
    "MULTISITE": "yes",
    "SERVER_NAME": "app1.example.com",
}


def _save(db, external_dir, pro_dir, variables, *, first_run):
    config = Configurator(str(_ROOT / "settings.json"), str(_ROOT / "core"), str(external_dir), str(pro_dir), dict(variables), _LOGGER)
    _, err = db.init_tables([config.get_settings(), config.get_plugins("core"), config.get_plugins("external"), config.get_plugins("pro")])
    assert not err, err
    saved = db.save_config(config.get_config(db, first_run=first_run), "scheduler", changed=False, explicit_keys=config.explicit_keys)
    assert not isinstance(saved, str), saved


def test_external_plugin_and_service_settings_survive_scheduler_restart(db, tmp_path, sched_main):
    seed_minimal(db)

    external_dir = tmp_path / "plugins"
    pro_dir = tmp_path / "pro-plugins"
    external_dir.mkdir()
    pro_dir.mkdir()

    # Build a real external plugin archive and store it in the DB
    staging = tmp_path / "staging" / "extplug"
    staging.mkdir(parents=True)
    (staging / "plugin.json").write_text(json.dumps(_MANIFEST))
    blob = create_plugin_tar_gz(staging, arc_root="extplug").getvalue()
    checksum = bytes_hash(blob, algorithm="sha256")

    plugin_entry = {
        "id": "extplug",
        "name": _MANIFEST["name"],
        "description": _MANIFEST["description"],
        "version": _MANIFEST["version"],
        "stream": _MANIFEST["stream"],
        "type": "external",
        "method": "scheduler",
        "data": blob,
        "checksum": checksum,
        "settings": dict(_MANIFEST["settings"]),
    }
    assert db.update_external_plugins([plugin_entry], delete_missing=False, per_plugin_commit=False) == ""

    # Configure a per-service setting for this external plugin (e.g., via autoconf/UI)
    add_service_setting(db, service_id="app1.example.com", setting_id="EXTPLUG_ENABLED", value="yes", method="autoconf")

    # Simulate stateless scheduler restart:
    # 1. First config save runs before external plugin files are restored to disk
    _save(db, external_dir, pro_dir, _POD_ENV, first_run=True)

    with session(db) as s:
        row = s.query(Services_settings).filter_by(service_id="app1.example.com", setting_id="EXTPLUG_ENABLED").first()
        assert row is not None and row.value == "yes"

    # 2. Restore external plugin archive to disk (as generate_external_plugins does)
    with tar_open(fileobj=create_plugin_tar_gz(staging, arc_root="extplug"), mode="r:gz") as tar:
        safe_tar_extractall(tar, external_dir)

    # 3. Second config save runs after plugin restoration
    snapshot = db.get_config()
    _save(db, external_dir, pro_dir, sched_main.build_save_variables(snapshot, _POD_ENV, db.get_plugins()), first_run=False)

    with session(db) as s:
        plugin_row = s.get(Plugins, "extplug")
        assert plugin_row is not None and plugin_row.checksum == checksum
        setting_row = s.query(Services_settings).filter_by(service_id="app1.example.com", setting_id="EXTPLUG_ENABLED").first()
        assert setting_row is not None and setting_row.value == "yes"

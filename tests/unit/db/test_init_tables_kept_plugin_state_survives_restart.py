"""State a kept plugin owns survives a first save that runs before its files are restored (BW-2535).

On a stateless scheduler pod (Kubernetes) the first config save runs with empty external and PRO
plugin directories, and the plugin archives are restored from the database only afterwards.
#4107 already keeps the settings, their selects and the global and service values of a plugin
that stays in the database. What a plugin owns besides its settings is state the restore cannot
rebuild from the manifest: the job cache (the PRO ACME plugin keeps its certificates there, so
losing it re-issues every certificate) and the job run history. Both hang off the job row.
"""

import pytest

from fixtures.seed import (
    FIXED_DT as _DT,
    add_global_value,
    add_jobs_cache_row,
    add_service,
    add_service_setting,
    make_core_plugin,
    make_external_plugin,
    make_general_settings,
    session,
)
from model import Global_values, Jobs, Jobs_cache, Jobs_runs, Plugins, Services_settings, Settings, Template_settings, Template_steps, Templates

pytestmark = pytest.mark.multiengine

JOB = {"name": "proplug-job", "file": "proplug-job.py", "every": "day", "reload": False}


def _desired():
    return [make_general_settings(), make_core_plugin("alpha")]


def _plugin(method="scheduler", jobs=None):
    plugin = make_external_plugin("proplug", method=method)
    plugin["jobs"] = [dict(JOB)] if jobs is None else jobs
    return plugin


def _seed(db, method="scheduler"):
    assert db.init_tables(_desired()) == (True, "")
    assert db.update_external_plugins([_plugin(method)], _type="pro") == ""
    add_service(db, "app1.example.com", method="autoconf")
    add_service_setting(db, service_id="app1.example.com", setting_id="PROPLUG_MS", value="from-autoconf", method="autoconf")
    add_global_value(db, setting_id="PROPLUG_GLOBAL", value="from-env", method="scheduler")
    add_jobs_cache_row(db, job_name="proplug-job", file_name="cert.pem", data=b"certificate")
    add_jobs_cache_row(db, job_name="proplug-job", service_id="app1.example.com", file_name="svc.pem", data=b"service certificate")
    with session(db) as s:
        s.add(Jobs_runs(job_name="proplug-job", success=True, start_date=_DT, end_date=_DT))


def _rows(db):
    with session(db) as s:
        return {
            "plugin": s.query(Plugins).filter_by(id="proplug").count(),
            "setting": s.query(Settings).filter_by(plugin_id="proplug").count(),
            "job": s.query(Jobs).filter_by(plugin_id="proplug").count(),
            "job_cache": s.query(Jobs_cache).filter_by(job_name="proplug-job").count(),
            "job_runs": s.query(Jobs_runs).filter_by(job_name="proplug-job").count(),
            "service_value": s.query(Services_settings).filter_by(setting_id="PROPLUG_MS").count(),
            "global_value": s.query(Global_values).filter_by(setting_id="PROPLUG_GLOBAL").count(),
        }


def test_jobs_cache_and_runs_of_a_kept_plugin_survive_a_save_without_its_files(db):
    _seed(db)
    before = _rows(db)
    assert before == {"plugin": 1, "setting": 2, "job": 1, "job_cache": 2, "job_runs": 1, "service_value": 1, "global_value": 1}

    db.init_tables(_desired())  # the first save of a fresh pod: no PRO plugin on disk yet

    assert _rows(db) == before
    # The restore pass that follows lists the plugin again and must find nothing to change but the call's own no-op.
    assert db.init_tables(_desired() + [_plugin()]) in ((False, ""), (True, ""))
    assert _rows(db) == before


def test_returning_plugin_that_dropped_its_job_still_loses_the_job_and_its_cache(db):
    # A plugin update that really removes a job (the plugin is listed, so it is not "kept") prunes that job and its state, as before.
    _seed(db)

    assert db.init_tables(_desired() + [_plugin(jobs=[])]) == (True, "")

    after = _rows(db)
    assert (after["job"], after["job_cache"], after["job_runs"]) == (0, 0, 0)
    assert after["plugin"] == 1 and after["setting"] == 2 and after["service_value"] == 1


def test_returning_plugin_that_dropped_a_setting_still_loses_it_and_its_values(db):
    # Same for a setting: the guard only covers plugins absent from the list.
    _seed(db)
    plugin = _plugin()
    del plugin["settings"]["PROPLUG_MS"]

    assert db.init_tables(_desired() + [plugin]) == (True, "")

    after = _rows(db)
    assert after["setting"] == 1 and after["service_value"] == 0
    assert after["global_value"] == 1 and after["job"] == 1 and after["job_cache"] == 2


@pytest.mark.parametrize("claimed", ["proplug-job", "PROPLUG-JOB"])
def test_job_name_claimed_by_an_incoming_plugin_is_replaced_by_it(db, claimed):
    # bw_jobs.name is the primary key across plugins (case-insensitive on MariaDB and MySQL): the kept row cannot coexist with the incoming one.
    _seed(db)
    incoming = make_core_plugin("replacement", settings={}, jobs=[{"name": claimed, "file": "x.py", "every": "hour"}])

    assert db.init_tables(_desired() + [incoming]) == (True, "")

    with session(db) as s:
        assert [(r.name, r.plugin_id) for r in s.query(Jobs).filter(Jobs.name.in_(("proplug-job", claimed)))] == [(claimed, "replacement")]
        assert s.query(Jobs_cache).filter_by(job_name="proplug-job").count() == 0


def test_uninstall_still_removes_the_plugin_with_its_jobs_cache_and_values(db):
    # An uninstall (UI or API) goes through delete_plugin, not init_tables: nothing is kept.
    _seed(db)

    assert db.delete_plugin("proplug", "scheduler") == ""

    assert _rows(db) == {"plugin": 0, "setting": 0, "job": 0, "job_cache": 0, "job_runs": 0, "service_value": 0, "global_value": 0}


@pytest.mark.parametrize("method", ["manual"])
def test_manual_plugin_absent_from_the_list_is_removed_with_its_jobs_and_cache(db, method):
    # A method="manual" plugin whose files are gone is a real removal: plugin, settings, values, jobs, cache and runs all go.
    _seed(db, method=method)

    db.init_tables(_desired())

    assert _rows(db) == {"plugin": 0, "setting": 0, "job": 0, "job_cache": 0, "job_runs": 0, "service_value": 0, "global_value": 0}


def test_template_values_of_a_kept_plugin_setting_survive_a_save_without_its_files(db):
    _seed(db)
    with session(db) as s:
        s.add(Templates(id="mine", plugin_id=None, name="mine", method="ui", creation_date=_DT, last_update=_DT))
        s.flush()
        s.add(Template_steps(id=1, template_id="mine", title="t", subtitle="s"))
        s.add(Template_settings(template_id="mine", setting_id="PROPLUG_MS", suffix=0, step_id=1, default="tpl", order=0))

    db.init_tables(_desired())

    with session(db) as s:
        assert [(r.template_id, r.setting_id, r.default) for r in s.query(Template_settings).filter_by(setting_id="PROPLUG_MS")] == [
            ("mine", "PROPLUG_MS", "tpl")
        ]

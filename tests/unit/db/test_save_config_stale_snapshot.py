"""A ``save_config`` built from a stale snapshot must not delete or revert what another save wrote in between.

The UI and the API read a full snapshot of the configuration, edit it, and hand it back to ``save_config`` as a whole:
every ui/api service missing from its ``SERVER_NAME`` is deleted with its settings, custom configs and job cache. Two
overlapping saves therefore lost the service the first one created, and both callers saw success. A version token
(``get_config_token``) read before the snapshot and compared, under the location write lock every save holds, inside
the save transaction refuses such a save: it returns ``STALE_CONFIG_MESSAGE`` and writes nothing.
"""

import pytest
from sqlalchemy import func, select

from fixtures.seed import (
    add_custom_config_row,
    add_jobs_cache_row,
    add_service,
    add_service_setting,
    make_core_plugin,
    make_general_settings,
    session,
)
from model import Custom_configs, Global_values, Jobs_cache, Services, Services_settings

pytestmark = pytest.mark.multiengine

STALE = "was modified by another change"


@pytest.fixture
def seeded(db):
    general = make_general_settings()
    general["IS_DRAFT"] = {"id": "is-draft", "context": "multisite", "default": "no", "help": "h", "label": "D", "regex": "^(yes|no)$", "type": "check"}
    db.init_tables([general, make_core_plugin("alpha", jobs=[{"name": "alpha-job", "file": "alpha.py", "every": "hour", "reload": False, "async": False}])])
    db.initialize_db("1.7.0", "Docker")
    assert isinstance(db.save_config({"MULTISITE": "yes", "SERVER_NAME": ""}, "api", changed=False), set)
    return db


def _snapshot(db):
    """What the API and the UI do: the version token first, then the full snapshot."""
    return db.get_config_token(), db.get_non_default_settings(methods=False, with_drafts=True)


def _with_service(conf, name, mode="keepalive"):
    conf = dict(conf)
    conf[f"{name}_IS_DRAFT"] = "no"
    conf[f"{name}_SERVER_NAME"] = name
    conf[f"{name}_ALPHA_MS"] = mode
    conf["SERVER_NAME"] = " ".join(sorted(set(conf.get("SERVER_NAME", "").split()) | {name}))
    return conf


def _without_service(conf, name):
    conf = {key: value for key, value in conf.items() if not key.startswith(f"{name}_")}
    conf["SERVER_NAME"] = " ".join(service for service in conf["SERVER_NAME"].split() if service != name)
    return conf


def _save(db, conf, token, method="api"):
    return db.save_config(conf, method, changed=True, config_token=token)


def _create(db, name, mode="keepalive"):
    """A complete read-modify-write of one caller, as the API does it."""
    token, conf = _snapshot(db)
    ret = _save(db, _with_service(conf, name, mode), token)
    assert isinstance(ret, set), ret
    with session(db) as s:
        s.add(Jobs_cache(job_name="alpha-job", service_id=name, file_name="cache.txt", data=b"x", checksum="sum"))
    add_custom_config_row(db, service_id=name, type="http", name=f"cc-{name}", method="api")


def _count(db, model, **filters):
    with session(db) as s:
        return s.scalar(select(func.count()).select_from(model).filter_by(**filters))


def _alpha_ms(db, service):
    with session(db) as s:
        row = s.scalars(select(Services_settings).filter_by(service_id=service, setting_id="ALPHA_MS")).first()
        return None if row is None else row.value


def _rows_of(db, service):
    return {
        "service": _count(db, Services, id=service),
        "settings": _count(db, Services_settings, service_id=service),
        "custom_configs": _count(db, Custom_configs, service_id=service),
        "job_cache": _count(db, Jobs_cache, service_id=service),
    }


class TestStaleSnapshotIsRefused:
    def test_a_save_older_than_a_create_does_not_delete_the_new_service(self, seeded):
        _create(seeded, "base.test")
        token_a, conf_a = _snapshot(seeded)  # save A starts here ...
        _create(seeded, "late.test")  # ... save B creates a service and commits
        before = _rows_of(seeded, "late.test")
        assert all(count >= 1 for count in before.values()), before

        conf_a["base.test_ALPHA_MS"] = "changed-by-a"
        ret = _save(seeded, conf_a, token_a)  # ... save A lands on top of it

        assert isinstance(ret, str) and STALE in ret, ret
        assert _rows_of(seeded, "late.test") == before
        assert _alpha_ms(seeded, "base.test") == "keepalive"

    def test_the_second_of_two_saves_from_one_snapshot_is_refused(self, seeded):
        _create(seeded, "base.test")
        token_a, conf_a = _snapshot(seeded)
        token_b, conf_b = _snapshot(seeded)  # both read the same state

        assert isinstance(_save(seeded, _with_service(conf_b, "from-b.test"), token_b), set)
        ret = _save(seeded, _with_service(conf_a, "from-a.test"), token_a)

        assert isinstance(ret, str) and STALE in ret, ret
        assert _count(seeded, Services, id="from-b.test") == 1
        assert _count(seeded, Services, id="from-a.test") == 0

        # the refused caller rereads and its change then applies on top of the current state
        token, conf = _snapshot(seeded)
        assert isinstance(_save(seeded, _with_service(conf, "from-a.test"), token), set)
        assert set(seeded.get_non_default_settings(methods=False, with_drafts=True)["SERVER_NAME"].split()) - {"default-server"} == {
            "base.test",
            "from-a.test",
            "from-b.test",
        }

    def test_a_stale_save_does_not_revert_a_setting_another_save_changed(self, seeded):
        _create(seeded, "base.test")
        _create(seeded, "other.test")
        token_a, conf_a = _snapshot(seeded)
        token_b, conf_b = _snapshot(seeded)
        conf_b["base.test_ALPHA_MS"] = "set-by-b"
        assert isinstance(_save(seeded, conf_b, token_b), set)

        conf_a["other.test_ALPHA_MS"] = "set-by-a"  # a change of a different service, built on the old values
        ret = _save(seeded, conf_a, token_a)

        assert isinstance(ret, str) and STALE in ret, ret
        assert _alpha_ms(seeded, "base.test") == "set-by-b"
        assert _alpha_ms(seeded, "other.test") == "keepalive"

    def test_a_draft_flipped_in_between_is_not_reverted(self, seeded):
        _create(seeded, "base.test")
        token_a, conf_a = _snapshot(seeded)
        token_b, conf_b = _snapshot(seeded)
        conf_b["base.test_IS_DRAFT"] = "yes"
        assert isinstance(_save(seeded, conf_b, token_b), set)

        assert STALE in _save(seeded, conf_a, token_a)
        with session(seeded) as s:
            assert s.get(Services, "base.test").is_draft is True

    def test_a_global_value_patched_in_between_makes_the_save_stale(self, seeded):
        """``PATCH /global_settings`` is a partial save with no token: the token still covers the rows it writes."""
        _create(seeded, "base.test")
        token, conf = _snapshot(seeded)

        assert isinstance(seeded.save_config({"ALPHA_GLOBAL": "patched"}, "api", changed=True, skip_service_management=True, partial=True), set)
        conf["base.test_ALPHA_MS"] = "edited-by-a"
        ret = _save(seeded, conf, token)

        assert isinstance(ret, str) and STALE in ret, ret
        with session(seeded) as s:
            assert s.scalars(select(Global_values).filter_by(setting_id="ALPHA_GLOBAL")).one().value == "patched"
        assert _alpha_ms(seeded, "base.test") == "keepalive"

    def test_the_token_is_compared_after_the_write_lock_is_taken(self, seeded, quiet_logger, monkeypatch):
        """A writer that commits while this save waits for the location lock must still be seen."""
        import db_methods.config_save as config_save
        from Database import Database

        _create(seeded, "base.test")
        token_a, conf_a = _snapshot(seeded)  # A's token is current when A starts its transaction
        other = Database(quiet_logger, sqlalchemy_string=seeded.database_uri, log=False)
        original = config_save.location_write_session
        fired = []

        def lock_after_b_commits(db, *args, **kwargs):
            if not fired:
                fired.append(True)
                token_b, conf_b = _snapshot(other)
                assert isinstance(_save(other, _with_service(conf_b, "late.test"), token_b), set)
            return original(db, *args, **kwargs)

        monkeypatch.setattr(config_save, "location_write_session", lock_after_b_commits)
        try:
            ret = _save(seeded, conf_a, token_a)
        finally:
            other.close()

        assert fired
        assert isinstance(ret, str) and STALE in ret, ret
        assert _count(seeded, Services, id="late.test") == 1


class TestCurrentSavesStillApply:
    def test_a_deliberate_delete_by_the_same_caller_still_deletes_everything(self, seeded):
        _create(seeded, "base.test")
        _create(seeded, "gone.test")
        token, conf = _snapshot(seeded)

        ret = _save(seeded, _without_service(conf, "gone.test"), token)

        assert isinstance(ret, set), ret
        assert _rows_of(seeded, "gone.test") == {"service": 0, "settings": 0, "custom_configs": 0, "job_cache": 0}
        assert _rows_of(seeded, "base.test")["service"] == 1

    def test_a_save_with_no_token_keeps_its_deliberate_full_replacement_behaviour(self, seeded):
        """The scheduler, autoconf, bwcli and restores send no token: they still replace what they own."""
        _create(seeded, "base.test")
        _create(seeded, "gone.test")
        _, conf = _snapshot(seeded)

        assert isinstance(seeded.save_config(_without_service(conf, "gone.test"), "api", changed=True), set)
        assert _count(seeded, Services, id="gone.test") == 0

    def test_a_change_the_save_does_not_depend_on_leaves_the_token_valid(self, seeded):
        """Custom configs, job cache and rows of other owners are not read from the snapshot: no false conflict."""
        _create(seeded, "base.test")
        token, conf = _snapshot(seeded)
        add_custom_config_row(seeded, service_id="base.test", type="http", name="added-later", method="api")
        add_jobs_cache_row(seeded, job_name="alpha-job", service_id="base.test", file_name="later.txt")
        add_service(seeded, "auto.test", method="autoconf")
        add_service_setting(seeded, service_id="auto.test", setting_id="ALPHA_MS", value="x", method="autoconf")

        conf["base.test_ALPHA_MS"] = "edited"
        ret = _save(seeded, conf, token)

        assert isinstance(ret, set), ret
        assert _alpha_ms(seeded, "base.test") == "edited"
        assert _count(seeded, Services, id="auto.test") == 1
        assert _count(seeded, Custom_configs, service_id="base.test", name="added-later") == 1

    def test_sequential_saves_each_with_a_fresh_token_all_apply(self, seeded):
        for name in ("a.test", "b.test", "c.test"):
            _create(seeded, name)
        _, conf = _snapshot(seeded)
        assert set(conf["SERVER_NAME"].split()) - {"default-server"} == {"a.test", "b.test", "c.test"}

    def test_a_refused_save_writes_nothing_and_holds_no_lock(self, seeded):
        _create(seeded, "base.test")
        token_a, conf_a = _snapshot(seeded)
        _create(seeded, "late.test")
        assert STALE in _save(seeded, _with_service(conf_a, "x.test"), token_a)
        # the next save proceeds at once: nothing is left locked by the refused one
        token, conf = _snapshot(seeded)
        assert isinstance(_save(seeded, _with_service(conf, "x.test"), token), set)
        assert _count(seeded, Services, id="x.test") == 1

    def test_a_read_only_database_still_reports_read_only(self, seeded):
        token, conf = _snapshot(seeded)
        seeded.readonly = True
        try:
            assert seeded.save_config(conf, "api", changed=True, config_token=token) == "The database is read-only, the changes will not be saved"
        finally:
            seeded.readonly = False

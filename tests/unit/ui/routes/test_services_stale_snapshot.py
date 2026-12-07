"""The /services convert and bulk-delete routes must not save a configuration snapshot older than the stored one.

Both routes read the whole configuration, edit it and hand it back to ``save_config`` as a complete replacement:
every ui/api service missing from its ``SERVER_NAME`` is deleted, and every value in it is rewritten. When another
save lands between the route's snapshot and its save, the stale save used to delete the service the other save
created. The routes now read ``get_config_token`` first and pass it on, so the save is refused and the refusal
reaches the user through the route's error flash.

Everything runs against a real ``Database`` and the real ``Config.gen_conf``; the competing save is driven
at the exact point between the route's snapshot and its save, no thread or timing involved.
"""

import io
from unittest.mock import Mock

import pytest
from sqlalchemy import func, select

from app.models.config import Config
from fixtures.seed import add_custom_config_row, add_jobs_cache_row, add_service, add_service_setting, make_core_plugin, make_general_settings, session
from model import Custom_configs, Jobs_cache, Services, Services_settings

STALE = "was modified by another change"


@pytest.fixture
def real(h, db, monkeypatch):
    """The services blueprint wired to a real ``Database`` and the real ``Config`` instead of mocks."""
    plugin = make_core_plugin("alpha", jobs=[{"name": "testjob", "file": "testjob.py", "every": "hour", "reload": False}])
    catalog = make_general_settings() | plugin["settings"] | {"IS_DRAFT": {"context": "multisite"}}
    db.init_tables([make_general_settings(), plugin])
    db.initialize_db("1.7.0", "Docker")
    assert isinstance(db.save_config({"MULTISITE": "yes", "SERVER_NAME": ""}, "ui", changed=False), set)

    config = Config.__new__(Config)
    config._Config__db = db
    config._Config__data = h.data
    config._Config__ignore_regex_check = False
    config.get_plugins_settings = Mock(return_value=catalog)

    routes = h.routes.services
    monkeypatch.setattr(routes, "DB", db)
    monkeypatch.setattr(routes, "BW_CONFIG", config)
    monkeypatch.setattr(routes, "wait_applying", lambda: None)
    return SimpleDb(h, db, config)


class SimpleDb:
    def __init__(self, h, db, config):
        self.h, self.db, self.config = h, db, config

    def add_service(self, name):
        """A complete read-modify-write of one UI save, token first."""
        token = self.db.get_config_token()
        conf = self.db.get_non_default_settings(methods=False, with_drafts=True)
        conf[f"{name}_IS_DRAFT"] = "no"
        conf[f"{name}_SERVER_NAME"] = name
        conf["SERVER_NAME"] = " ".join(sorted(set(conf.get("SERVER_NAME", "").split()) | {name}))
        ret = self.db.save_config(conf, "ui", changed=True, config_token=token)
        assert isinstance(ret, set), ret

    def count(self, name):
        with session(self.db) as s:
            return s.scalar(select(func.count()).select_from(Services).filter_by(id=name))

    def settings_of(self, name):
        with session(self.db) as s:
            return {row.setting_id: row.value for row in s.scalars(select(Services_settings).filter_by(service_id=name))}

    def is_draft(self, name):
        with session(self.db) as s:
            return s.get(Services, name).is_draft

    def race_once(self, owner, attribute, name):
        """Run a competing save right after the route's own read of the configuration, once."""
        original = getattr(owner, attribute)
        fired = []

        def snapshot_then_compete(*args, **kwargs):
            snapshot = original(*args, **kwargs)  # the route now holds its snapshot ...
            if not fired:
                fired.append(True)
                self.add_service(name)  # ... and another save commits before the route saves
                self.competing_settings = self.settings_of(name)
            return snapshot

        setattr(owner, attribute, snapshot_then_compete)

    def queued(self):
        return [(item["content"], item["type"]) for item in self.h.data["TO_FLASH"]]


def test_convert_refuses_a_snapshot_older_than_a_competing_save(real):
    real.add_service("base.test")
    real.race_once(real.db, "get_config", "late.test")

    real.h.client().post("/services/convert", data={"services": "base.test", "convert_to": "draft"})

    assert real.count("late.test") == 1, "the service another save created was deleted by the stale convert"
    assert real.is_draft("base.test") is False, "the refused convert must not apply"
    assert any(kind == "error" and STALE in content for content, kind in real.queued()), real.queued()
    assert real.h.data["CONFIG_CHANGED"] is False and real.h.data["RELOADING"] is False


def test_convert_without_a_competing_save_still_applies(real):
    real.add_service("base.test")

    real.h.client().post("/services/convert", data={"services": "base.test", "convert_to": "draft"})

    assert real.is_draft("base.test") is True
    assert not [item for item in real.queued() if item[1] == "error"], real.queued()


def test_bulk_delete_refuses_a_snapshot_older_than_a_competing_save(real):
    real.add_service("base.test")
    real.add_service("gone.test")
    real.race_once(real.config, "get_config", "late.test")

    real.h.client().post("/services/delete", data={"services": "gone.test"})

    assert real.count("late.test") == 1, "the service another save created was deleted by the stale bulk delete"
    assert real.settings_of("late.test") == real.competing_settings, "the stale delete rewrote the other save's settings"
    assert real.count("gone.test") == 1, "the refused delete must not apply"
    assert any(kind == "error" and STALE in content for content, kind in real.queued()), real.queued()
    assert real.h.data["CONFIG_CHANGED"] is False and real.h.data["RELOADING"] is False


def test_bulk_delete_without_a_competing_save_still_applies(real):
    real.add_service("base.test")
    real.add_service("gone.test")

    real.h.client().post("/services/delete", data={"services": "gone.test"})

    assert real.count("gone.test") == 0 and real.count("base.test") == 1
    assert not [item for item in real.queued() if item[1] == "error"], real.queued()


def test_service_edit_preserves_api_change_to_omitted_setting(real, monkeypatch):
    name = "base.test"
    real.add_service(name)
    add_service_setting(real.db, service_id=name, setting_id="ALPHA_MS", value="before", method="ui")
    read_config = real.db.get_config
    api_writes = []

    def read_then_edit(*args, **kwargs):
        snapshot = read_config(*args, **kwargs)
        if kwargs.get("service") == name and not api_writes:
            token = real.db.get_config_token()
            conf = real.db.get_non_default_settings(methods=False, with_drafts=True)
            conf[f"{name}_ALPHA_MS"] = "api change"
            api_writes.append(real.db.save_config(conf, "api", config_token=token))
        return snapshot

    monkeypatch.setattr(real.db, "get_config", read_then_edit)
    response = real.h.client().post(f"/services/{name}", data={"csrf_token": "t", "SERVER_NAME": name, "IS_DRAFT": "yes"})

    assert response.status_code == 302
    assert len(api_writes) == 1 and isinstance(api_writes[0], set)
    assert real.settings_of(name)["ALPHA_MS"] == "api change", real.queued()
    assert real.is_draft(name) is False
    assert any(kind == "error" and STALE in content for content, kind in real.queued()), real.queued()


@pytest.mark.parametrize("concurrent", ["api", "republish", None])
def test_mixed_bulk_delete_is_atomic(real, monkeypatch, concurrent):
    draft, online = "draft.test", "online.test"
    real.add_service(online)
    add_service(real.db, draft, method="autoconf", is_draft=True)
    for service_id in (draft, online):
        add_service_setting(real.db, service_id=service_id, setting_id="ALPHA_MS", value="stored", method="autoconf" if service_id == draft else "ui")
        add_custom_config_row(real.db, service_id=service_id)
        add_jobs_cache_row(real.db, service_id=service_id)

    if concurrent == "api":
        real.race_once(real.config, "get_config", "late.test")
    elif concurrent == "republish":
        get_services = real.db.get_services

        def read_then_republish(**kwargs):
            services = get_services(**kwargs)
            with session(real.db) as s:
                s.get(Services, draft).is_draft = False
            return services

        monkeypatch.setattr(real.db, "get_services", read_then_republish)

    real.h.client().post("/services/delete", data={"services": f"{draft},{online}"})

    for name in (draft, online):
        assert real.count(name) == int(bool(concurrent)), real.queued()
        assert real.settings_of(name).get("ALPHA_MS") == ("stored" if concurrent else None)
        with session(real.db) as s:
            for table in (Custom_configs, Jobs_cache):
                assert s.scalar(select(func.count()).select_from(table).filter_by(service_id=name)) == int(bool(concurrent))
    if concurrent:
        assert real.is_draft(draft) is (concurrent != "republish")
        assert any(kind == "error" and STALE in content for content, kind in real.queued()), real.queued()
        assert real.h.data["CONFIG_CHANGED"] is False
    else:
        assert any(kind == "success" for _, kind in real.queued()), real.queued()


@pytest.mark.parametrize("existing,requested", [("app", "app_api"), ("app_api", "app")])
def test_create_refuses_overlapping_service_ids(real, existing, requested):
    real.add_service(existing)
    add_service_setting(real.db, service_id=existing, setting_id="ALPHA_MS", value="original", method="ui")
    before = real.db.get_non_default_settings(methods=False, with_drafts=True)
    client = real.h.client()

    client.post("/services/new", data={"csrf_token": "t", "SERVER_NAME": requested, "ALPHA_MS": "new"})

    assert any(kind == "error" and requested in text and existing in text and "prefix" in text for text, kind in real.h.flashes(client))
    assert [row["id"] for row in real.db.get_services(with_drafts=True)] == [existing]
    assert real.db.get_non_default_settings(methods=False, with_drafts=True) == before


@pytest.mark.parametrize("existing,requested", [("app", "app_api"), ("app_api", "app")])
def test_import_refuses_overlapping_service_ids(real, existing, requested):
    real.add_service(existing)
    before = real.db.get_non_default_settings(methods=False, with_drafts=True)

    real.h.client().post(
        "/services/import",
        data={"services_file": (io.BytesIO(f"imp_SERVER_NAME={requested}\n".encode()), "services.env")},
        content_type="multipart/form-data",
    )

    assert any(kind == "error" and requested in text and existing in text and "prefix" in text for text, kind in real.queued()), real.queued()
    assert [row["id"] for row in real.db.get_services(with_drafts=True)] == [existing]
    assert real.db.get_non_default_settings(methods=False, with_drafts=True) == before

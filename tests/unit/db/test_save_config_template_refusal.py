"""``save_config(..., refuse_unknown_templates=...)``: a caller that checked a template before the save asks for the refusal under the lock.

``PUT /global_settings/config`` checks a changed ``USE_TEMPLATE`` before it saves, outside the transaction, and by default
``save_config`` refuses an unknown template only for the web UI and the API (``None``). ``True`` refuses for any method, under the
location lock, with the same text, so a ``delete_template`` that lands between the caller's check and the commit cannot leave a
dangling reference; ``False`` never refuses.
"""

import pytest
from db_methods import config_save  # type: ignore
from db_methods.config_save import DatabaseConfigSaveMixin  # type: ignore
from fixtures.seed import add_global_value
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from test_location_guard_templates import SERVICE, _assert_lock_released, _pause_before_delete, _race_writers, _seed, _template
from test_template_location_guard import _proxy_at

METHODS = ["ui", "api", "scheduler", "autoconf", "wizard", "manual", "download"]
PERSON_METHODS = ("ui", "api")
GLOBAL_REFUSAL = 'Invalid setting USE_TEMPLATE: unknown template "typo" at position 1'


@pytest.mark.parametrize("method", METHODS)
def test_true_refuses_an_unknown_template_whatever_the_method(db, method):
    _seed(db)

    error = db.save_config({"USE_TEMPLATE": "typo"}, method, skip_service_management=True, refuse_unknown_templates=True)

    assert error == GLOBAL_REFUSAL
    assert "USE_TEMPLATE" not in db.get_non_default_settings()


@pytest.mark.parametrize("method", ["scheduler", "manual"])
def test_true_refuses_a_service_level_template_with_the_same_text(db, method):
    _seed(db, multisite=None)
    _template(db, "medium", _proxy_at("/"))
    key = f"{SERVICE}_USE_TEMPLATE"

    error = db.save_config({"MULTISITE": "yes", "SERVER_NAME": SERVICE, key: "gone medium typo"}, method, refuse_unknown_templates=True)

    assert error == f'Invalid setting {key}: unknown template "gone" at position 1, unknown template "typo" at position 3'
    assert key not in db.get_non_default_settings()


@pytest.mark.parametrize("method", METHODS)
def test_none_keeps_the_rule_of_the_method(db, method):
    _seed(db, multisite=None)

    result = db.save_config({"USE_TEMPLATE": "typo"}, method, skip_service_management=True)

    if method in PERSON_METHODS:
        assert result == GLOBAL_REFUSAL
    else:
        assert isinstance(result, set)
        assert db.get_non_default_settings()["USE_TEMPLATE"] == "typo"


@pytest.mark.parametrize("method", METHODS)
def test_false_never_refuses(db, method):
    _seed(db, multisite=None)

    assert isinstance(db.save_config({"USE_TEMPLATE": "typo"}, method, skip_service_management=True, refuse_unknown_templates=False), set)
    assert db.get_non_default_settings()["USE_TEMPLATE"] == "typo"


@pytest.mark.parametrize("method", ["scheduler", "manual"])
def test_true_does_not_refuse_an_unchanged_stored_template(db, method):
    _seed(db, multisite=None)
    add_global_value(db, setting_id="USE_TEMPLATE", value="legacy")

    assert isinstance(db.save_config({"USE_TEMPLATE": "legacy"}, method, skip_service_management=True, refuse_unknown_templates=True), set)


@pytest.mark.parametrize("method", ["scheduler", "manual"])
def test_true_accepts_a_known_template(db, method):
    _seed(db, multisite=None)
    _template(db, "medium", _proxy_at("/"))

    assert isinstance(db.save_config({"USE_TEMPLATE": "medium"}, method, skip_service_management=True, refuse_unknown_templates=True), set)
    assert db.get_non_default_settings()["USE_TEMPLATE"] == "medium"


def test_the_flag_survives_the_conflict_retry(db, monkeypatch):
    """The retry after a lost insert race replays the call: it must carry the flag, or the second attempt would take another rule."""
    _seed(db, multisite=None)
    calls = []
    original = DatabaseConfigSaveMixin.save_config

    def spy(self, *args, **kwargs):
        calls.append(kwargs.get("refuse_unknown_templates"))
        return original(self, *args, **kwargs)

    commits = []
    real_commit = Session.commit

    def commit(self):
        commits.append(1)
        if len(commits) == 1:
            raise IntegrityError("stmt", {}, Exception("duplicate"))
        return real_commit(self)

    monkeypatch.setattr(DatabaseConfigSaveMixin, "save_config", spy)
    monkeypatch.setattr(Session, "commit", commit)

    result = db.save_config({"USE_TEMPLATE": "typo"}, "manual", skip_service_management=True, refuse_unknown_templates=False)

    assert isinstance(result, set)
    assert calls == [False, False]


@pytest.mark.parametrize("first", ["delete", "save"])
def test_a_save_that_asks_for_the_refusal_never_leaves_a_ghost_next_to_a_delete(db, monkeypatch, first):
    """``method="manual"`` with the flag, against ``delete_template``: the reference is checked under the location lock, so never both succeed."""
    _seed(db)
    _template(db, "medium", _proxy_at("/"))
    delete = lambda: db.delete_template("medium")  # noqa: E731
    save = lambda: db.save_config({"USE_TEMPLATE": "medium"}, "manual", skip_service_management=True, refuse_unknown_templates=True)  # noqa: E731

    if first == "delete":
        delete_result, save_result = _race_writers(db, monkeypatch, delete, save, _pause_before_delete(monkeypatch))
        assert delete_result == ""
        assert save_result == 'Invalid setting USE_TEMPLATE: unknown template "medium" at position 1'
        assert "USE_TEMPLATE" not in db.get_non_default_settings()
    else:
        original = config_save.location_settings_changed

        def pause(after_preflight):
            def changed(*args, **kwargs):
                result = original(*args, **kwargs)
                after_preflight()
                return result

            monkeypatch.setattr(config_save, "location_settings_changed", changed)

        save_result, delete_result = _race_writers(db, monkeypatch, save, delete, pause)
        # The save committed first and the template is now in use, so the delete refuses.
        assert not isinstance(save_result, str)
        assert delete_result == "Template is currently used by the global settings"
        assert db.get_non_default_settings()["USE_TEMPLATE"] == "medium"
    assert not (delete_result == "" and not isinstance(save_result, str)), "both succeeded: the save references a template the delete removed"
    _assert_lock_released(db)

"""Easy mode of a service, the half that lives in the database: an Easy edit is an ordinary service override, and "Reset to
template" removes it.

The page saves the whole configuration with the method ``ui`` (``Config.edit_service`` -> ``save_config``). These tests run that
real save against a real database, with two template layers that disagree on one setting, and read the effective value back the way
the page does (``get_config(methods=True)``), so what is pinned is the stored result, not a mock's call list.
"""

import pytest

from fixtures.seed import make_core_plugin, make_general_settings, session
from model import Services_settings

pytestmark = pytest.mark.slow

SERVICE = "app.example.com"


def _settings():
    text = {"context": "multisite", "help": "h", "label": "L", "regex": "^.*$", "type": "text"}
    return {
        "ALPHA_MODE": {"id": "alpha-mode", "default": "off", **text},
        "ALPHA_LEVEL": {"id": "alpha-level", "default": "1", **text},
        "ALPHA_FLAG": {"id": "alpha-flag", "context": "multisite", "default": "no", "help": "h", "label": "L", "regex": "^(yes|no)$", "type": "check"},
    }


@pytest.fixture
def layered(db):
    general = make_general_settings() | {
        "USE_TEMPLATE": {
            "id": "use-template",
            "context": "multisite",
            "default": "",
            "help": "h",
            "label": "T",
            "regex": "^.*$",
            "type": "multivalue",
            "separator": " ",
        }
    }
    db.init_tables([general, make_core_plugin("alpha", settings=_settings())])
    db.initialize_db("1.7.0", "Docker")
    # `low` and `high` both set ALPHA_MODE; `high` is applied later. Only `low` sets ALPHA_FLAG.
    assert (
        db.create_template(
            "low",
            name="Low",
            settings={"ALPHA_MODE": "detect", "ALPHA_FLAG": "yes", "ALPHA_LEVEL": "5"},
            steps=[{"title": "S", "settings": ["ALPHA_MODE", "ALPHA_FLAG", "ALPHA_LEVEL"]}],
        )
        == ""
    )
    assert db.create_template("high", name="High", settings={"ALPHA_MODE": "block"}, steps=[{"title": "S", "settings": ["ALPHA_MODE"]}]) == ""
    saved = db.save_config(
        {"MULTISITE": "yes", "SERVER_NAME": SERVICE, f"{SERVICE}_SERVER_NAME": SERVICE, f"{SERVICE}_USE_TEMPLATE": "low high"},
        "ui",
    )
    assert not isinstance(saved, str), saved
    return db


def _own_rows(db):
    with session(db) as s:
        return {row.setting_id: (row.value, row.method) for row in s.query(Services_settings).filter_by(service_id=SERVICE)}


def _effective(db, key):
    return db.get_config(methods=True, with_drafts=True)[f"{SERVICE}_{key}"]


def _save_service(db, **changes):
    """What the page does: the whole configuration, with the posted keys replaced."""
    config = db.get_config(with_drafts=True)
    config.update({f"{SERVICE}_{key}": value for key, value in changes.items()})
    result = db.save_config(config, "ui")
    assert not isinstance(result, str), result


def test_the_layers_alone_give_the_last_template_s_value(layered):
    effective = _effective(layered, "ALPHA_MODE")

    assert effective["value"] == "block"
    assert effective["method"] == "default"
    assert effective["template"] == "high"
    assert "ALPHA_MODE" not in _own_rows(layered)


def test_an_easy_edit_is_an_ordinary_service_override_that_wins_over_every_layer(layered):
    _save_service(layered, ALPHA_MODE="custom")

    assert _own_rows(layered)["ALPHA_MODE"] == ("custom", "ui")
    effective = _effective(layered, "ALPHA_MODE")
    assert effective["value"] == "custom"
    assert effective["method"] == "ui"


def test_reset_to_template_posts_the_layer_value_and_the_override_goes_away(layered):
    _save_service(layered, ALPHA_MODE="custom")
    assert "ALPHA_MODE" in _own_rows(layered)

    # "Reset to template" posts what the layers give: the last template's value, `block`.
    _save_service(layered, ALPHA_MODE="block")

    assert "ALPHA_MODE" not in _own_rows(layered)
    effective = _effective(layered, "ALPHA_MODE")
    assert effective["value"] == "block"
    assert effective["method"] == "default"
    assert effective["template"] == "high"


def test_a_value_only_an_earlier_layer_sets_is_reset_to_that_layer(layered):
    _save_service(layered, ALPHA_LEVEL="9")
    assert _own_rows(layered)["ALPHA_LEVEL"] == ("9", "ui")

    _save_service(layered, ALPHA_LEVEL="5")

    assert "ALPHA_LEVEL" not in _own_rows(layered)
    assert _effective(layered, "ALPHA_LEVEL")["template"] == "low"


def test_typing_the_earlier_layer_s_value_is_an_override_because_the_later_layer_wins(layered):
    # `low` says detect, `high` (later) says block: detect differs from the winner, so it is the service's own value.
    _save_service(layered, ALPHA_MODE="detect")

    assert _own_rows(layered)["ALPHA_MODE"] == ("detect", "ui")
    assert _effective(layered, "ALPHA_MODE")["value"] == "detect"


def test_an_edit_leaves_the_other_settings_of_the_service_alone(layered):
    _save_service(layered, ALPHA_MODE="custom", ALPHA_FLAG="no")

    assert _own_rows(layered)["ALPHA_FLAG"] == ("no", "ui")

    _save_service(layered, ALPHA_MODE="block")

    assert _own_rows(layered)["ALPHA_FLAG"] == ("no", "ui")
    assert "ALPHA_MODE" not in _own_rows(layered)

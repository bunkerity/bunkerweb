"""What the database keeps for a NEW service when the web UI posts no ``USE_TEMPLATE`` and when it posts ``low`` (BW-2924).

``Config.new_service`` seeds ``gen_conf`` with the global config and adds the posted keys under ``<server>_``; the
service row for ``USE_TEMPLATE`` exists only when the key was posted. These tests build that payload and save it
through the real ``Database.save_config`` (``ui`` method), then read the service back with ``get_config`` and
``get_services``, the calls the service page and the services list use.
"""

from fixtures.seed import add_global_value, seed_minimal, session
from model import Services_settings
from sqlalchemy import select

SERVICE = "www.example.com"


def _create_service(db, posted):
    """The payload of ``Config.new_service`` for a plain (non-clone) service: global config + posted keys under the server name."""
    conf = db.get_config(global_only=True, methods=False)
    for key, value in ({"SERVER_NAME": SERVICE} | posted).items():
        conf[f"{SERVICE}_{key}"] = value
    conf["SERVER_NAME"] = " ".join(filter(None, [conf.get("SERVER_NAME", ""), SERVICE]))
    return db.save_config(conf, "ui", changed=True)


def _setup(db):
    seed_minimal(db)
    add_global_value(db, setting_id="MULTISITE", value="yes")
    assert (
        db.create_template(
            "low",
            name="Low",
            settings={"SECURITY_MODE": "detect"},
            steps=[{"title": "S", "settings": ["SECURITY_MODE"]}],
        )
        == ""
    )


def _rows(db):
    with session(db) as s:
        return {row.setting_id: (row.value, row.method) for row in s.scalars(select(Services_settings).filter_by(service_id=SERVICE))}


def test_a_service_saved_without_use_template_stores_no_template_and_no_low(db):
    _setup(db)
    assert isinstance(_create_service(db, {}), set)
    assert "USE_TEMPLATE" not in _rows(db)
    view = db.get_config(methods=True, service=SERVICE)
    assert view["USE_TEMPLATE"]["value"] == ""
    assert view["SECURITY_MODE"]["value"] == "block"  # the setting default, not the `low` template value
    assert [s["template"] for s in db.get_services() if s["id"] == SERVICE] == [""]


def test_a_service_saved_with_low_stores_the_template_and_takes_its_defaults(db):
    _setup(db)
    assert isinstance(_create_service(db, {"USE_TEMPLATE": "low"}), set)
    assert _rows(db)["USE_TEMPLATE"] == ("low", "ui")
    view = db.get_config(methods=True, service=SERVICE)
    assert view["SECURITY_MODE"]["value"] == "detect"
    assert view["SECURITY_MODE"]["template"] == "low"
    assert [s["template"] for s in db.get_services() if s["id"] == SERVICE] == ["low"]


# --------------------------------------------------------------------------------------
# an existing service: the template selector moves or clears the stored template
# --------------------------------------------------------------------------------------
def _edit_service(db, posted):
    """The payload of ``Config.edit_service``: the global config plus what the page posted for the service, nothing carried over."""
    return _create_service(db, posted)


def _service_with(db, template):
    _setup(db)
    assert db.create_template("medium", name="Medium", settings={"SECURITY_MODE": "block"}, steps=[{"title": "S", "settings": ["SECURITY_MODE"]}]) == ""
    assert isinstance(_create_service(db, {"USE_TEMPLATE": template}), set)
    assert _rows(db)["USE_TEMPLATE"] == (template, "ui")


def test_changing_an_existing_service_to_no_template_clears_the_stored_template(db):
    """The page posts no ``USE_TEMPLATE`` for "No template": the stored row, the page view and the services list all drop it."""
    _service_with(db, "low")
    assert db.get_config(methods=True, service=SERVICE)["SECURITY_MODE"]["value"] == "detect"
    assert isinstance(_edit_service(db, {}), set)
    assert "USE_TEMPLATE" not in _rows(db)
    view = db.get_config(methods=True, service=SERVICE)
    assert view["USE_TEMPLATE"]["value"] == ""
    assert view["SECURITY_MODE"]["value"] == "block" and not view["SECURITY_MODE"].get("template")
    assert [s["template"] for s in db.get_services() if s["id"] == SERVICE] == [""]


def test_changing_an_existing_service_to_another_template_stores_it(db):
    _service_with(db, "low")
    assert isinstance(_edit_service(db, {"USE_TEMPLATE": "medium"}), set)
    assert _rows(db)["USE_TEMPLATE"] == ("medium", "ui")
    assert [s["template"] for s in db.get_services() if s["id"] == SERVICE] == ["medium"]
    view = db.get_config(methods=True, service=SERVICE)
    assert view["SECURITY_MODE"]["value"] == "block" and view["SECURITY_MODE"]["template"] == "medium"


def test_saving_an_existing_service_with_its_template_keeps_it(db):
    _service_with(db, "low")
    assert isinstance(_edit_service(db, {"USE_TEMPLATE": "low"}), set)
    assert _rows(db)["USE_TEMPLATE"] == ("low", "ui")

"""A client string outside an enum column is refused: SQLite stores it and every later read of that table raises ``LookupError``."""

import pytest

pytestmark = pytest.mark.slow

BAD_USER_VALUES = [{"theme": "system"}, {"theme": ""}, {"method": "nope"}]


@pytest.fixture
def users(db):
    assert db.create_ui_user("admin", b"hash", ["admin"], method="ui", admin=True) == ""
    return db


@pytest.mark.parametrize("values", BAD_USER_VALUES)
def test_a_user_update_keeps_the_account_readable(users, values):
    error = users.update_ui_user("admin", b"hash", None, **({"method": "ui"} | values))

    assert error.startswith("Invalid")
    assert users.get_ui_user(username="admin", as_dict=True)["theme"] == "light"


@pytest.mark.parametrize("values", BAD_USER_VALUES)
def test_a_user_is_not_created_with_it(users, values):
    error = users.create_ui_user("bob", b"hash", ["reader"], **values)

    assert error.startswith("Invalid")
    assert users.get_ui_user(username="bob") is None


@pytest.mark.parametrize("values", [{"type": "nope"}, {"method": "nope"}, {"method": None}])
def test_a_bulk_config_save_is_refused_and_writes_nothing(db, values):
    kept = {"type": "http", "name": "kept", "data": "# kept", "method": "autoconf"}
    assert db.save_custom_configs([kept], "autoconf") == ""

    error = db.save_custom_configs([{"type": "http", "name": "bad", "data": "# bad", "method": "autoconf"} | values], "autoconf")

    assert error.startswith("Refusing to save custom configs")
    assert [item["name"] for item in db.get_custom_configs(with_data=False)] == ["kept"]


def test_a_bulk_plugin_save_is_refused_and_writes_nothing(db):
    plugin = {
        "id": "myplug",
        "name": "My plugin",
        "description": "d",
        "version": "1.0",
        "stream": "no",
        "method": "nope",
        "settings": {},
        "data": b"x",
        "checksum": "c",
    }

    error = db.update_external_plugins([plugin], _type="external", delete_missing=False)

    assert error.startswith("Invalid value in plugin")
    assert "myplug" not in [item["id"] for item in db.get_plugins(_type="all", with_data=False, with_settings=False)]


SETTING = {"context": "global", "default": "", "help": "h", "id": "x", "label": "l", "regex": "^.*$", "type": "text"}


@pytest.mark.parametrize(
    "manifest",
    [
        {"stream": "maybe"},
        {"settings": {"MY_X": SETTING | {"type": "string"}}},
        {"settings": {"MY_X": SETTING | {"context": "site"}}},
        {"jobs": [{"name": "my-job", "file": "my.py", "every": "monthly", "reload": False}]},
    ],
)
def test_an_uploaded_manifest_with_an_unknown_value_is_not_stored(db, manifest):
    plugin = {"id": "myplug", "name": "My plugin", "description": "d", "version": "1.0", "stream": "no", "method": "ui", "settings": {}} | manifest

    error = db.update_external_plugins([plugin | {"data": b"x", "checksum": "c"}], _type="ui", delete_missing=False)

    assert error.startswith("Invalid value in plugin")
    assert "myplug" not in [item["id"] for item in db.get_plugins(_type="all", with_data=False)]
    assert db.get_jobs() == {}


def test_a_template_with_an_unknown_method_is_not_stored(db):
    step = {"title": "s", "subtitle": "", "settings": [], "configs": []}

    error = db.create_template("mytpl", name="mytpl", settings={}, steps=[step], method="nope")

    assert error.startswith("Invalid template method")
    assert "mytpl" not in db.get_templates()

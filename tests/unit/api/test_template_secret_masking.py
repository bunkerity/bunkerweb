"""A template can hold a password or a private key; a caller who may not update it must read the mask.

`GET /templates`, `GET /templates/{id}` and `GET /templates/{id}/export` returned every setting default as stored, so a read-only
token read the credentials. They now follow the rule of `GET /global_settings` (same helpers, `app/utils.py`): a caller without
`templates_update` on the template gets `********` for each secret setting, an update-capable caller (admin included, which is
what the UI is) gets the real values. The write routes (create, update, import) refuse the mask as a value for a secret.

The Biscuit decision itself (`caller_may_write`) is covered by `tests/unit/api_app/test_secret_setting_masking.py`; here it is
answered by the test and the permission the routes ask for is asserted. Values are placeholders.
"""

from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest

from test_templates_router_errors import ROUTER  # noqa: E402  # type: ignore

MASK = "********"
SECRET_ROWS = [SimpleNamespace(id="REDIS_PASSWORD", type="password"), SimpleNamespace(id="CUSTOM_SSL_KEY_DATA", type="file")]
STORED = {
    "REDIS_PASSWORD": "stored-redis-secret",
    "CUSTOM_SSL_KEY_DATA_1": "stored-private-key",
    "BLACKLIST_IP_URLS": "https://u:stored-pass@h.example/x",
    "LOG_LEVEL": "info",
}
REQUEST = object()


@pytest.fixture
def db(monkeypatch):
    fake = Mock()
    session = MagicMock()
    session.query.return_value.filter.return_value.all.return_value = SECRET_ROWS
    fake._db_session = MagicMock()
    fake._db_session.return_value.__enter__.return_value = session
    fake.get_templates.side_effect = lambda: {"web": {"name": "Web", "settings": dict(STORED), "configs": {}, "steps": []}}
    fake.get_template_details.side_effect = lambda template_id: {
        "id": template_id,
        "name": "Web",
        "settings": [{"key": key, "setting_id": key, "default": value, "step_id": 1, "order": index} for index, (key, value) in enumerate(STORED.items())],
        "steps": [],
        "configs": [],
    }
    fake.create_template.return_value = ""
    fake.update_template.return_value = ""
    monkeypatch.setattr(ROUTER, "get_db", lambda: fake)
    return fake


@pytest.fixture
def may_update(monkeypatch):
    """Answer `caller_may_write` and record what the routes ask for."""
    state = SimpleNamespace(allowed=False, asked=[])

    def answer(_request, resource_type, permission, resource_id="*"):
        state.asked.append((resource_type, permission, resource_id))
        return state.allowed

    monkeypatch.setattr(ROUTER, "caller_may_write", answer)
    return state


def _body(response):
    return response.content


class TestReaderGetsTheMask:
    def test_list(self, db, may_update):
        settings = _body(ROUTER.list_templates(REQUEST))["templates"]["web"]["settings"]

        assert settings["REDIS_PASSWORD"] == MASK and settings["CUSTOM_SSL_KEY_DATA_1"] == MASK
        assert settings["BLACKLIST_IP_URLS"] == f"https://{MASK}@h.example/x"
        assert settings["LOG_LEVEL"] == "info"
        assert "stored-" not in str(settings)

    def test_detail(self, db, may_update):
        rows = {row["key"]: row["default"] for row in _body(ROUTER.get_template("web", REQUEST))["template"]["settings"]}

        assert rows["REDIS_PASSWORD"] == MASK and rows["CUSTOM_SSL_KEY_DATA_1"] == MASK
        assert rows["BLACKLIST_IP_URLS"] == f"https://{MASK}@h.example/x"
        assert rows["LOG_LEVEL"] == "info"

    def test_detail_keeps_the_other_row_fields(self, db, may_update):
        row = _body(ROUTER.get_template("web", REQUEST))["template"]["settings"][0]

        assert row["key"] == "REDIS_PASSWORD" and row["step_id"] == 1 and row["order"] == 0

    def test_export(self, db, may_update):
        settings = _body(ROUTER.export_template("web", REQUEST))["settings"]

        assert settings["REDIS_PASSWORD"] == MASK and settings["CUSTOM_SSL_KEY_DATA_1"] == MASK
        assert settings["LOG_LEVEL"] == "info"
        assert "stored-" not in str(settings)

    def test_the_routes_ask_for_the_update_permission_of_the_template(self, db, may_update):
        ROUTER.list_templates(REQUEST)
        ROUTER.get_template("web", REQUEST)
        ROUTER.export_template("web", REQUEST)

        assert set(may_update.asked) == {("templates", "templates_update", "web")}


class TestWriterGetsTheValues:
    def test_list(self, db, may_update):
        may_update.allowed = True

        assert _body(ROUTER.list_templates(REQUEST))["templates"]["web"]["settings"] == STORED

    def test_detail(self, db, may_update):
        may_update.allowed = True

        rows = {row["key"]: row["default"] for row in _body(ROUTER.get_template("web", REQUEST))["template"]["settings"]}
        assert rows == STORED

    def test_export(self, db, may_update):
        may_update.allowed = True

        assert _body(ROUTER.export_template("web", REQUEST))["settings"] == STORED

    def test_the_catalog_is_not_read_for_a_writer(self, db, may_update):
        may_update.allowed = True

        ROUTER.list_templates(REQUEST)

        db._db_session.assert_not_called()


class TestWritesRefuseTheMask:
    def test_create(self, db):
        response = ROUTER.create_template(ROUTER.TemplateCreateRequest(id="web", name="Web", settings={"REDIS_PASSWORD": MASK}, steps=[{"title": "S"}]))

        assert response.status_code == 400 and "REDIS_PASSWORD" in response.content["message"]
        db.create_template.assert_not_called()

    def test_update(self, db):
        response = ROUTER.update_template("web", ROUTER.TemplateUpdateRequest(settings={"CUSTOM_SSL_KEY_DATA_1": MASK}))

        assert response.status_code == 400 and "CUSTOM_SSL_KEY_DATA_1" in response.content["message"]
        db.update_template.assert_not_called()

    def test_update_with_a_masked_url(self, db):
        response = ROUTER.update_template("web", ROUTER.TemplateUpdateRequest(settings={"BLACKLIST_IP_URLS": f"https://{MASK}@h.example/x"}))

        assert response.status_code == 400
        db.update_template.assert_not_called()

    def test_import(self, db):
        package = {
            "format": "bunkerweb-template/1",
            "id": "web",
            "name": "Web",
            "settings": {"REDIS_PASSWORD": MASK},
            "steps": [{"title": "S", "settings": ["REDIS_PASSWORD"]}],
        }

        response = ROUTER.import_template(package)

        assert response.status_code == 400 and "REDIS_PASSWORD" in response.content["message"]
        db.create_template.assert_not_called()
        db.update_template.assert_not_called()

    def test_the_mask_stays_a_legal_value_for_a_setting_that_is_not_a_secret(self, db):
        response = ROUTER.update_template("web", ROUTER.TemplateUpdateRequest(settings={"LOG_LEVEL": MASK}))

        assert response.status_code == 200
        db.update_template.assert_called_once()

    def test_a_real_secret_value_is_stored(self, db):
        assert ROUTER.update_template("web", ROUTER.TemplateUpdateRequest(settings={"REDIS_PASSWORD": "new-secret"})).status_code == 200

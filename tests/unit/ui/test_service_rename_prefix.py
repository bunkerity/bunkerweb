"""Only a change of service ID can introduce a new settings prefix conflict."""

from json import loads
from pathlib import Path
from unittest.mock import Mock

import pytest
from flask import Flask, session

from app.i18n import init_i18n
from app.models.config import Config


def _config(old, other):
    cfg = Config.__new__(Config)
    api = Mock()
    api.save_config.return_value = {}
    cfg._Config__api_client = api
    cfg.get_services = Mock(return_value=[{"SERVER_NAME": old}, {"SERVER_NAME": other}])
    cfg.get_config = Mock(return_value={})
    cfg.get_plugins_settings = Mock(return_value={key: {"context": "multisite"} for key in ("SERVER_NAME", "IS_DRAFT")})
    return cfg, api


@pytest.mark.parametrize("new,other", [("app", "app_api"), ("app_api", "app")])
def test_rename_prefix_conflict_is_translated_before_save(new, other):
    ui = Path(__file__).resolve().parents[3] / "src/ui"
    app = Flask(__name__, root_path=str(ui))
    app.secret_key = "test"
    init_i18n(app)
    cfg, api = _config("old", other)
    with app.test_request_context():
        session["language"] = "fr"
        catalog = loads((ui / "app/static/locales/fr.json").read_text(encoding="utf-8"))
        expected = catalog["services"]["flash"]["service_prefix_conflict"].replace("{{name}}", new).replace("{{other}}", other)
        assert cfg.edit_service("old", {"SERVER_NAME": new}) == (expected, 1)
    api.save_config.assert_not_called()


@pytest.mark.parametrize(
    "old,new,other",
    [("old", "new", "app"), ("app alias", "app_api", "other"), ("app", "app", "app_api"), ("app", "app alias", "app_api")],
)
def test_edit_without_new_prefix_conflict_saves(old, new, other):
    cfg, api = _config(old, other)
    _, error = cfg.edit_service(old, {"SERVER_NAME": new})
    assert error == 0
    api.save_config.assert_called_once()

"""A template write the location guard refuses answers 400 with the guard's text, never 500.

The router maps a DB refusal by its text (``_error_status``). The guard's refusal reaches it through
the real database here, so a reworded refusal that happened to look like a failed commit (``An error
occurred while``) or an ownership refusal would be caught.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "db"))  # the guard's shared fixtures live beside the db tests

from test_location_guard_templates import SERVICE, _redirect, _seed, _template, _use_template  # noqa: E402  # type: ignore
from test_templates_router_errors import ROUTER  # noqa: E402  # type: ignore


def test_a_template_edit_the_location_guard_refuses_is_a_400(db, monkeypatch):
    _seed(db)
    proxy = {"USE_REVERSE_PROXY": "yes", "REVERSE_PROXY_HOST": "http://upstream-server:8080", "REVERSE_PROXY_URL": "/free"}
    _template(db, "web", proxy)
    _use_template(db, "web")
    assert db.attach_redirect(_redirect(db, from_path="/taken"), SERVICE) == ""
    monkeypatch.setattr(ROUTER, "get_db", lambda: db)
    settings = proxy | {"REVERSE_PROXY_URL": "/taken"}

    response = ROUTER.update_template("web", ROUTER.TemplateUpdateRequest(settings=settings, steps=[{"title": "S", "settings": list(settings)}]))

    assert response.status_code == 400
    assert f"{SERVICE} already serves /taken through an attached resource" in response.content["message"]
    assert ROUTER.update_template("web", ROUTER.TemplateUpdateRequest(name="Renamed")).status_code == 200

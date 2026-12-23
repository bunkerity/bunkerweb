"""``GET /users/{username}/sessions?current_session_id=…`` hands the database an integer.

A query parameter is text. The column is an integer, and PostgreSQL refuses to compare the two, where SQLite and MariaDB convert:
the profile page of every web UI user answered 500 on PostgreSQL.

Run with:

    BW_API_APP_LANE=1 .venv-unit/bin/python -m pytest tests/unit/api_app/test_user_sessions_query.py
"""

from test_config_token_route import client  # noqa: E402,F401  (fixture; the import also bootstraps the guard)

import app.routers.users as users_mod  # noqa: E402


def test_the_current_session_id_is_an_integer(client, monkeypatch):  # noqa: F811
    client.db.get_ui_user_sessions.return_value = []
    monkeypatch.setattr(users_mod, "get_db", lambda: client.db)
    client.app.include_router(users_mod.router)

    assert client.get("/users/alice/sessions", params={"current_session_id": 7}).status_code == 200
    assert client.db.get_ui_user_sessions.call_args.args == ("alice", 7)
    assert client.get("/users/alice/sessions").status_code == 200
    assert client.db.get_ui_user_sessions.call_args.args == ("alice", None)

"""`POST /instances` and `PATCH /instances/{hostname}` answer 422 for a `name` or `server_name` over 256 characters.

`Database.add_instance` refuses such a value with an error string the route maps to 500, and `update_instance_fields`
stored it (SQLite) or leaked the raw `DataError` (other engines). Client input must not give a 500. Real `Database`.

Run with:

    BW_API_APP_LANE=1 .venv-unit/bin/python -m pytest tests/unit/api_app/test_instance_text_length.py
"""

from types import SimpleNamespace

import pytest

from _api_http_helpers import ADMIN_HEADERS, router_client

import app.routers.instances as instances

LIMIT = 256


@pytest.fixture
def client(monkeypatch, db):
    db.initialize_db("1.7.0", "Docker")
    assert db.add_instance("bw-ok", 5000, "bwapi", "manual") == ""
    monkeypatch.setattr(instances, "api_config", SimpleNamespace(internal_api_host_header="bwapi", internal_api_port=5000))
    return router_client(monkeypatch, instances, db)


@pytest.mark.parametrize("column", ["name", "server_name"])
def test_post_over_the_limit_is_a_422_and_nothing_is_stored(client, db, column):
    response = client.post("/instances", json={"hostname": "bw-new", "port": 5000, column: "x" * (LIMIT + 1)}, headers=ADMIN_HEADERS)

    assert response.status_code == 422, response.text
    assert not db.get_instance("bw-new")


@pytest.mark.parametrize("column", ["name", "server_name"])
def test_post_at_the_limit_is_stored(client, db, column):
    response = client.post("/instances", json={"hostname": "bw-new", "port": 5000, column: "x" * LIMIT}, headers=ADMIN_HEADERS)

    assert response.status_code == 201, response.text
    assert db.get_instance("bw-new")[column] == "x" * LIMIT


@pytest.mark.parametrize("column", ["name", "server_name"])
def test_patch_over_the_limit_is_a_422_and_keeps_the_row(client, db, column):
    before = db.get_instance("bw-ok")[column]

    response = client.patch("/instances/bw-ok", json={column: "x" * (LIMIT + 1)}, headers=ADMIN_HEADERS)

    assert response.status_code == 422, response.text
    assert db.get_instance("bw-ok")[column] == before


@pytest.mark.parametrize("column", ["name", "server_name"])
def test_patch_at_the_limit_is_stored(client, db, column):
    response = client.patch("/instances/bw-ok", json={column: "x" * LIMIT}, headers=ADMIN_HEADERS)

    assert response.status_code == 200, response.text
    assert db.get_instance("bw-ok")[column] == "x" * LIMIT

"""`PATCH /instances/{hostname}` refuses a bad `https_port` with a 422, like `port`.

The route validated `port` only. A `https_port` of `70000` reached `Database.update_instance_fields`, which refuses it with
an error string the route does not map: the caller got a 500 for a mistake of its own. Real `Database`.

Run with:

    BW_API_APP_LANE=1 .venv-unit/bin/python -m pytest tests/unit/api_app/test_instance_patch_https_port.py
"""

import pytest

from _api_http_helpers import ADMIN_HEADERS, router_client

import app.routers.instances as instances


@pytest.fixture
def client(monkeypatch, db):
    db.initialize_db("1.7.0", "Docker")
    assert db.add_instance("bw-ok", 5000, "bwapi", "manual") == ""
    return router_client(monkeypatch, instances, db)


@pytest.mark.parametrize("value", [70000, 0, -1, 65536])
def test_a_https_port_out_of_range_is_a_422_and_nothing_is_stored(client, db, value):
    before = db.get_instance("bw-ok")

    response = client.patch("/instances/bw-ok", json={"https_port": value}, headers=ADMIN_HEADERS)

    assert response.status_code == 422, response.text
    assert "https_port" in response.json()["message"]
    assert db.get_instance("bw-ok")["https_port"] == before["https_port"]


@pytest.mark.parametrize("value", [1, 5443, 65535])
def test_a_https_port_in_range_is_stored(client, db, value):
    response = client.patch("/instances/bw-ok", json={"https_port": value}, headers=ADMIN_HEADERS)

    assert response.status_code == 200, response.text
    assert db.get_instance("bw-ok")["https_port"] == value


def test_the_http_port_check_is_unchanged(client):
    assert client.patch("/instances/bw-ok", json={"port": 70000}, headers=ADMIN_HEADERS).status_code == 422

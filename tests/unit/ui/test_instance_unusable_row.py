"""The Instances page and the instance actions survive a row whose port nothing can be reached on.

1.6.18 stored `5000x` and `70000` in `bw_instances.port`. `API.from_instance` raises `ValueError` for them, and the page that
lets an operator see and correct the instance answered 500 (the list comprehension in `InstancesUtils.get_instances`, and
`Instance.from_hostname` behind ping and stop). The bad instance is now listed as `down`, every action that dials it fails
with a message instead of reporting success, and the healthy instances are unaffected.
"""

from unittest.mock import MagicMock

import pytest

from app.models.instance import Instance, InstancesUtils

BASE = {
    "method": "ui",
    "type": "static",
    "creation_date": "2026-10-26T12:00:00",
    "last_seen": "2026-10-26T12:00:00",
    "server_name": "bwapi",
    "listen_https": False,
    "https_port": 5443,
}


def row(hostname, port, status="up"):
    return {"hostname": hostname, "name": hostname.upper(), "status": status, "port": port, **BASE}


@pytest.fixture
def client():
    api_client = MagicMock()
    rows = {r["hostname"]: r for r in (row("bw-first", 5000), row("bw-bad", 70000), row("bw-text", "5000x"), row("bw-last", 5000))}
    api_client.get_instances.return_value = list(rows.values())
    api_client.get_instance.side_effect = rows.get
    return api_client


def test_the_list_holds_every_row_and_shows_the_bad_ones_as_down(client):
    listed = InstancesUtils(api_client=client).get_instances()

    assert [(i.hostname, i.status) for i in listed] == [("bw-first", "up"), ("bw-bad", "down"), ("bw-text", "down"), ("bw-last", "up")]


def test_a_bad_row_is_never_in_the_up_list_the_fleet_actions_use(client):
    assert [i.hostname for i in InstancesUtils(api_client=client).get_instances(status="up")] == ["bw-first", "bw-last"]


def test_the_down_filter_lists_the_bad_rows(client):
    assert [i.hostname for i in InstancesUtils(api_client=client).get_instances(status="down")] == ["bw-bad", "bw-text"]


@pytest.mark.parametrize("action", ["ping", "stop", "restart"])
def test_an_action_on_a_bad_instance_fails_instead_of_reporting_success(client, action):
    instance = Instance.from_hostname("bw-bad", client)

    message = getattr(instance, action)()
    message = message[0] if isinstance(message, tuple) else message

    assert message.startswith("Can't"), message


def test_ban_and_unban_on_a_bad_instance_fail(client):
    instance = Instance.from_hostname("bw-text", client)

    assert instance.ban("203.0.113.5", 3600, "test", "global").startswith("Can't ban")
    assert instance.unban("203.0.113.5").startswith("Can't unban")


def test_the_healthy_instance_still_gets_a_real_client(client):
    healthy = InstancesUtils(api_client=client).get_instances()[0]

    assert [api.endpoint for api in healthy.apiCaller.apis] == ["http://bw-first:5000/"]

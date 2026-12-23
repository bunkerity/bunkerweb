"""A skipped row must be visible even when the database write was durable."""

from unittest.mock import Mock

import pytest

from test_api_token_fallback import _build_cli


@pytest.mark.parametrize("action", ["ban", "unban", "bans", "json"])
@pytest.mark.parametrize("healthy", [True, False])
def test_missing_instances_are_named(monkeypatch, action, healthy):
    rows = [{"hostname": "bad", "port": "5000x"}]
    if healthy:
        rows.append({"hostname": "good", "port": 5000})
    cli = _build_cli(monkeypatch, variables="", instances=rows)
    cli._CLI__db.get_bans.return_value = []
    cli._CLI__db.upsert_ban.return_value = cli._CLI__db.revoke_ban.return_value = ""
    monkeypatch.setattr(cli, "_CLI__lease_tools", lambda: None)
    for api in cli.apis:
        api.request = Mock(return_value=(True, "", 200, {"status": "success", "data": []}))

    if action == "ban":
        ok, text = cli.ban("192.0.2.1", 60, "test")
    elif action == "unban":
        ok, text = cli.unban("192.0.2.1")
    else:
        ok, text = cli.bans(json_output=action == "json")

    assert ok == (healthy and action != "json")
    assert "bad" in text
    if healthy:
        cli.apis[0].request.assert_called_once()
        if action == "bans":
            assert "good Bans" in text
    elif action in ("ban", "unban"):
        assert "database" in text
    if action == "json":
        assert "\x1b" not in text

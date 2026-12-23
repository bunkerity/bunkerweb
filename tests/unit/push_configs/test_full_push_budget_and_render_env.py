"""The full push gives the cache upload the budget of a worker round, and the render child reads `LOG_LEVEL` when `CUSTOM_LOG_LEVEL` is empty."""

from unittest.mock import Mock

from test_snapshot_all_kinds import _load


def test_the_cache_upload_budget_grows_with_the_fleet_as_a_round_does(tmp_path, monkeypatch):
    push = _load(tmp_path)
    push.db = None
    monkeypatch.setenv("SERVER_NAME", " ".join(f"s{index}.example.com" for index in range(30)))
    push.CACHE_PATH.mkdir(parents=True)
    caller = Mock(apis=[Mock()])

    push._push_one_kind(caller, push.CACHE_PATH, "/cache", capture_to=tmp_path / "capture")

    assert caller.send_files.call_args.kwargs["timeout"] == (5, 90)


def test_an_empty_custom_log_level_does_not_hide_log_level(tmp_path, monkeypatch):
    push = _load(tmp_path)
    monkeypatch.delenv("CUSTOM_LOG_LEVEL", raising=False)
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    push.subprocess_run = Mock(return_value=Mock(returncode=0))

    push._render_nginx_configs(tmp_path / "out")

    env = push.subprocess_run.call_args.kwargs["env"]
    assert "CUSTOM_LOG_LEVEL" not in env and env["LOG_LEVEL"] == "DEBUG"

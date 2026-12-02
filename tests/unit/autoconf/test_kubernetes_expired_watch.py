"""An expired Kubernetes watch resumes from the current version and resyncs, instead of looping on a replay (dev 8f734f1cb, #4215)."""

from types import SimpleNamespace as NS
from unittest.mock import MagicMock, Mock

import pytest

from _port_helpers import K8S, bare_controller

EXPIRED = "Expired: too old resource version: 5 (9)"


class Stop(BaseException):
    pass


def lister_at(version="100"):
    return MagicMock(return_value=NS(metadata=NS(resource_version=version)))


def service_event(version, name="svc"):
    return {"type": "ADDED", "object": name, "raw_object": {"metadata": {"resourceVersion": version}}}


class FakeWatch:
    """Each `stream()` call consumes one scripted step: an exception to raise or an iterable of events."""

    def __init__(self):
        self.script = []
        self.calls = []
        self.sleeps = []
        self.resource_version = None

    def stream(self, what, **kwargs):
        self.calls.append((what, kwargs, self.resource_version))
        step = self.script.pop(0)
        if isinstance(step, BaseException):
            raise step
        return iter(step)


@pytest.fixture
def fake_watch(monkeypatch, tmp_path):
    watch = FakeWatch()
    monkeypatch.setattr(K8S, "HEALTHY_PATH", tmp_path / "autoconf.healthy")
    monkeypatch.setattr(K8S.watch, "Watch", lambda: watch)
    monkeypatch.setattr(K8S, "sleep", watch.sleeps.append)
    monkeypatch.setattr(K8S, "time", lambda: 0.0)
    return watch


@pytest.fixture
def ctrl():
    return bare_controller()


def expired(reason=EXPIRED):
    return K8S.ApiException(status=410, reason=reason)


def versions(watch):
    return [call[2] for call in watch.calls]


def test_an_expired_watch_lists_once_and_resumes_from_the_listed_version(ctrl, fake_watch):
    lister = lister_at("100")
    fake_watch.script += [expired(), [service_event("101")], Stop()]

    gen = ctrl._get_stream_with_retries("service", lister)
    event = next(gen)
    with pytest.raises(Stop):
        next(gen)

    assert event["raw_object"]["metadata"]["resourceVersion"] == "101"
    lister.assert_called_once_with(limit=1, _request_timeout=K8S.API_REQUEST_TIMEOUT)
    assert versions(fake_watch) == [None, "100", "101"]


def test_an_http_level_410_is_treated_like_an_expired_stream(ctrl, fake_watch):
    fake_watch.script += [expired("Gone"), Stop()]

    with pytest.raises(Stop):
        next(ctrl._get_stream_with_retries("service", lister_at("100")))

    assert versions(fake_watch) == [None, "100"]


def test_a_gateway_api_lister_returns_a_plain_dict(ctrl, fake_watch):
    lister = MagicMock(return_value={"metadata": {"resourceVersion": "77"}, "items": []})
    fake_watch.script += [expired(), Stop()]

    with pytest.raises(Stop):
        next(ctrl._get_stream_with_retries("httproute", lister))

    assert versions(fake_watch) == [None, "77"]


def test_when_the_version_cannot_be_read_the_watch_falls_back_to_a_replay_without_a_full_list(ctrl, fake_watch):
    lister = MagicMock(side_effect=K8S.ApiException(status=500, reason="boom"))
    fake_watch.script += [expired(), Stop()]

    with pytest.raises(Stop):
        next(ctrl._get_stream_with_retries("service", lister))

    lister.assert_called_once_with(limit=1, _request_timeout=K8S.API_REQUEST_TIMEOUT)
    assert versions(fake_watch) == [None, None]


def test_repeated_expiry_backs_off_and_never_busy_loops(ctrl, fake_watch):
    lister = lister_at("100")
    fake_watch.script += [expired() for _ in range(8)]

    with pytest.raises(RuntimeError, match="Failed to watch service after 8 retries"):
        next(ctrl._get_stream_with_retries("service", lister, retries=8))

    assert lister.call_count == 8
    assert len(fake_watch.calls) == 8
    assert fake_watch.sleeps == [1, 2, 4, 8, 16, 30, 30]
    # "Starting" once and the first expiry: the repeats are warnings, not a flood of info lines.
    assert ctrl._logger.info.call_count == 2
    assert any("expired 2 times in a row, retrying in 1 seconds" in str(call) for call in ctrl._logger.warning.call_args_list)


def test_the_first_expiry_is_visible_at_info_level(ctrl, fake_watch):
    fake_watch.script += [expired(), Stop()]

    with pytest.raises(Stop):
        next(ctrl._get_stream_with_retries("service", lister_at("100")))

    ctrl._logger.info.assert_any_call("Kubernetes watch for service expired, resuming from resourceVersion 100")
    assert fake_watch.sleeps == []


def test_a_stream_that_lived_long_resets_the_expiry_backoff(ctrl, fake_watch, monkeypatch):
    now = [0.0]
    monkeypatch.setattr(K8S, "time", lambda: now[0])

    def lived_long():
        now[0] += 100
        return
        yield

    lister = lister_at("100")
    fake_watch.script += [expired(), lived_long(), expired(), Stop()]

    with pytest.raises(Stop):
        next(ctrl._get_stream_with_retries("service", lister))

    assert lister.call_count == 2
    assert fake_watch.sleeps == []


def test_an_expired_watch_asks_for_one_resync(ctrl, fake_watch, monkeypatch):
    monkeypatch.setattr(K8S, "time", lambda: 50.0)
    fake_watch.script += [expired(), Stop()]

    with pytest.raises(Stop):
        next(ctrl._get_stream_with_retries("service", lister_at("100")))

    assert ctrl._pending_apply is True
    assert ctrl._apply_retry_at == 50.0


def test_the_resync_is_requested_even_when_the_version_cannot_be_read(ctrl, fake_watch):
    # The replay of an empty kind reports nothing, so an object deleted during the gap would stay deployed without it.
    fake_watch.script += [expired(), Stop()]

    with pytest.raises(Stop):
        next(ctrl._get_stream_with_retries("service", MagicMock(side_effect=K8S.ApiException(status=500, reason="boom"))))

    assert ctrl._pending_apply is True
    assert ctrl._apply_retry_at is not None


def test_the_worker_tick_applies_the_state_the_expired_watch_missed(ctrl, fake_watch):
    fake_watch.script += [expired(), Stop()]
    with pytest.raises(Stop):
        next(ctrl._get_stream_with_retries("service", lister_at("100")))
    ctrl._log_event_summary = Mock()
    ctrl._update_settings = Mock()
    ctrl.get_instances = Mock(return_value=[])
    ctrl.get_services = Mock(return_value=[])  # the Service was deleted while the watch was down
    ctrl.get_configs = Mock(return_value=({}, {}))
    ctrl.update_needed = Mock(return_value=True)
    ctrl.have_to_wait = Mock(return_value=False)
    ctrl.apply_config = Mock(return_value=True)
    ctrl._set_autoconf_loaded = Mock()

    ctrl._retry_deferred_apply()

    ctrl.apply_config.assert_called_once_with()
    assert ctrl._pending_apply is False


def test_bookmarks_advance_the_version_without_being_events(ctrl, fake_watch, monkeypatch):
    now = [0.0]
    monkeypatch.setattr(K8S, "time", lambda: now[0])

    def bookmark_then_long_close():
        yield {"type": "BOOKMARK", "object": None, "raw_object": {"metadata": {"resourceVersion": "99"}}}
        now[0] += 100

    fake_watch.script += [bookmark_then_long_close(), [service_event("120")], Stop()]

    gen = ctrl._get_stream_with_retries("service", "lister")
    event = next(gen)
    with pytest.raises(Stop):
        next(gen)

    assert event["type"] == "ADDED"
    assert fake_watch.calls[0][1]["allow_watch_bookmarks"] is True
    assert versions(fake_watch)[1] == "99"
    assert ctrl._pending_apply is False

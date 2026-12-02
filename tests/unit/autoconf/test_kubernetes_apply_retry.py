"""A failed reconciliation stays pending until the retry worker applies it, and the settings worker retries pending work (dev 450f2b93a, #4107)."""

from contextlib import nullcontext
from unittest.mock import Mock

import pytest

from _port_helpers import BASE, K8S, bare_controller


class StopLoop(BaseException):
    """Stop a loop at its sleep boundary."""


@pytest.fixture
def ctrl(monkeypatch, tmp_path):
    controller = bare_controller()
    clock = [100.0]
    controller._clock = clock
    monkeypatch.setattr(K8S, "time", lambda: clock[0])
    monkeypatch.setattr(K8S, "HEALTHY_PATH", tmp_path / "healthy")
    controller._debounce_delay = 0
    controller._last_event_time = 0
    controller._first_start = True
    controller._event_summary = {}
    controller._log_event_summary = Mock()
    controller._api = Mock()
    controller._api.expect_errors = lambda: nullcontext()
    controller._update_settings = Mock()
    controller.have_to_wait = Mock(return_value="")
    controller.get_instances = Mock(return_value=[])
    controller.get_services = Mock(return_value=[{"SERVER_NAME": "app.example.com"}])
    controller.get_configs = Mock(return_value=({}, {}))
    controller.update_needed = Mock(return_value=True)
    controller.apply_config = Mock(return_value=True)
    controller._set_autoconf_loaded = Mock()
    controller._sync_status = Mock()
    controller._process_event = Mock(return_value=True)
    return controller


def run_watch(ctrl, monkeypatch):
    def one_event(*_args):
        yield {"type": "ADDED"}
        raise RuntimeError("watch has no more events")

    def stop_sleep(_seconds):
        # The watch backoff must sleep outside the apply lock.
        assert ctrl._internal_lock.acquire(blocking=False)
        ctrl._internal_lock.release()
        raise StopLoop

    monkeypatch.setattr(ctrl, "_get_stream_with_retries", one_event)
    monkeypatch.setattr(K8S, "sleep", stop_sleep)
    with pytest.raises(StopLoop):
        ctrl._watch("httproute", None)


def fail(ctrl, phase):
    if phase == "apply_false":
        ctrl.apply_config.return_value = False
    elif phase == "apply_raise":
        ctrl.apply_config.side_effect = RuntimeError("temporary save failure")
    else:
        ctrl.get_services.side_effect = RuntimeError("temporary list failure")


@pytest.mark.parametrize("entrypoint", ["watch", "idle"])
@pytest.mark.parametrize("phase", ["apply_false", "apply_raise", "discovery"])
def test_a_failed_reconciliation_is_retried_without_a_new_watch_event(ctrl, monkeypatch, entrypoint, phase):
    fail(ctrl, phase)
    if entrypoint == "watch":
        run_watch(ctrl, monkeypatch)
    else:
        ctrl._pending_apply = True
        ctrl._trigger_apply_if_idle()

    assert ctrl._pending_apply is True
    assert ctrl._apply_retry_at == 110.0
    # Before the cooldown the worker tick does nothing.
    ctrl._clock[0] += 9
    ctrl.apply_config.reset_mock()
    ctrl.get_services.reset_mock()
    ctrl._retry_deferred_apply()
    ctrl.apply_config.assert_not_called()
    ctrl.get_services.assert_not_called()

    # Recovery: the next tick after the cooldown applies once, then goes quiet.
    ctrl.apply_config.side_effect = None
    ctrl.apply_config.return_value = True
    ctrl.get_services.side_effect = None
    ctrl._clock[0] += 1
    ctrl._retry_deferred_apply()
    ctrl.apply_config.assert_called_once_with()
    assert ctrl._pending_apply is False
    assert ctrl._apply_retry_at is None
    ctrl._clock[0] += 10
    ctrl._retry_deferred_apply()
    ctrl.apply_config.assert_called_once_with()


@pytest.mark.parametrize("entrypoint", ["watch", "idle"])
def test_a_successful_apply_does_not_queue_a_retry(ctrl, monkeypatch, entrypoint):
    if entrypoint == "watch":
        run_watch(ctrl, monkeypatch)
    else:
        ctrl._pending_apply = True
        ctrl._trigger_apply_if_idle()

    ctrl.apply_config.assert_called_once_with()
    assert ctrl._pending_apply is False
    assert ctrl._apply_retry_at is None


def test_a_failed_watch_stream_does_not_queue_an_apply(ctrl, monkeypatch):
    def failed_stream(*_args):
        raise RuntimeError("watch disconnected")

    monkeypatch.setattr(ctrl, "_get_stream_with_retries", failed_stream)
    monkeypatch.setattr(K8S, "sleep", Mock(side_effect=StopLoop))
    with pytest.raises(StopLoop):
        ctrl._watch("httproute", None)

    assert ctrl._pending_apply is False
    assert ctrl._apply_retry_at is None
    ctrl.apply_config.assert_not_called()


class StopWorker(BaseException):
    """Stop the real settings worker at its next sleep, outside its exception handler."""


def run_two_ticks(ctrl, monkeypatch, after_tick):
    sleeps = []

    def sleep(seconds):
        sleeps.append(seconds)
        if len(sleeps) > 1:
            after_tick(len(sleeps) - 1)
        if len(sleeps) == 3:
            raise StopWorker

    monkeypatch.setattr(BASE, "sleep", sleep)
    with pytest.raises(StopWorker):
        ctrl._settings_recheck_worker()
    assert ctrl._internal_lock.acquire(blocking=False)
    ctrl._internal_lock.release()


@pytest.fixture
def worker(ctrl):
    ctrl._settings_recheck_interval = 300
    ctrl.settings_changed = Mock(return_value=False)
    ctrl.has_pending_work = Mock(return_value=False)
    ctrl.get_configs = Mock(return_value=({}, {}))
    return ctrl


def test_the_settings_worker_applies_pending_work_even_when_the_settings_did_not_change(worker, monkeypatch):
    pending = [True]
    worker.has_pending_work.side_effect = lambda: pending[0]

    def after_tick(tick):
        pending[0] = False  # the first forced apply cleared the retained work

    run_two_ticks(worker, monkeypatch, after_tick)

    worker.apply_config.assert_called_once_with(force=True)


def test_the_settings_worker_does_nothing_without_pending_work_or_a_settings_change(worker, monkeypatch):
    run_two_ticks(worker, monkeypatch, lambda _tick: None)

    worker.apply_config.assert_not_called()

"""FIX-CERT-27 step 1: a cache push owed by a job that finishes inside another round's window is never dropped.

The certbot jobs used to send the cache and reload the instances themselves because the shared reload lease
(`bw:reload_pending`) was thought able to drop the push of a job that finished while another round held it. They stop
delivering and exit `1`, so the guarantee has to live in `_request_reload_debounced`. These tests drive two jobs finishing in
one window (job A holds the lease and has built its tar, job B writes its files and then asks for a round) and pin that a
later send carries B's files, or that the debt is recorded until one does.
"""

from unittest.mock import Mock

import pytest

from test_delivery_guarantees import BROKER, LOGGER, TASKS
from test_reload_broadcast import _LockRedis, _checked_send, _with_redis


class _Cluster:
    """A worker cache directory (a dict) and the fleet's view of it: every send records what the directory held at that moment."""

    def __init__(self):
        self.disk = {"a.pem": "A"}
        self.sent = []
        self.apis = Mock()
        self.apis.send_files = Mock(side_effect=self._send)
        self.apis.send_to_apis = Mock(return_value=(True, {}))
        self.b_done = False
        self.during_send = None  # called with the number of the send, inside it, after the tar was built

    def _send(self, *_args, **kwargs):
        self.sent.append(dict(self.disk))
        if self.during_send is not None:
            self.during_send(len(self.sent))
        _checked_send(**kwargs)
        return True


def _job_b_finishes(cluster):
    """Job B writes its file, then does what `execute_job` does for an exit 1: ask for a round on the broker, while A holds the lease."""
    b = Mock()
    b.send_files = Mock(return_value=True)
    b.send_to_apis = Mock(return_value=(True, {}))

    def finish(number):
        if number != 1:
            return
        cluster.disk["b.pem"] = "B"
        TASKS._request_reload_debounced(b, BROKER, LOGGER)
        cluster.b_done = True

    cluster.during_send = finish
    return b


def test_the_holder_sends_again_after_a_job_that_finished_inside_its_window():
    client = _LockRedis()
    cluster = _Cluster()
    b = _job_b_finishes(cluster)
    with _with_redis(client):
        TASKS._request_reload_debounced(cluster.apis, BROKER, LOGGER)

    # B lost the lease and sent nothing itself.
    b.send_files.assert_not_called()
    b.send_to_apis.assert_not_called()
    # The tar of the first send was built before B wrote: only a later send can carry B's file.
    assert "b.pem" not in cluster.sent[0]
    assert len(cluster.sent) == 2 and cluster.sent[-1].get("b.pem") == "B"
    assert cluster.apis.send_to_apis.call_count == 2, "the instances were reloaded after the send that carried B's file"
    # Settled: no debt, no lease left behind.
    assert TASKS.RELOAD_OWED_KEY not in client.keys
    assert TASKS.RELOAD_LOCK_KEY not in client.keys and TASKS.RELOAD_DIRTY_KEY not in client.keys


def test_a_job_that_finished_before_the_tar_is_carried_by_the_first_send():
    """The same window the other way round: B's flag is raised before the holder claims it, so one send carries both and no extra round runs."""
    client = _LockRedis()
    cluster = _Cluster()
    b = Mock()

    original_delete = client.delete

    def delete(key):
        # B finishes (writes, flags, loses the lease) right before the holder claims the flag.
        if key == TASKS.RELOAD_DIRTY_KEY and "b.pem" not in cluster.disk:
            cluster.disk["b.pem"] = "B"
            TASKS._request_reload_debounced(b, BROKER, LOGGER)
        return original_delete(key)

    client.delete = delete
    with _with_redis(client):
        TASKS._request_reload_debounced(cluster.apis, BROKER, LOGGER)

    b.send_files.assert_not_called()
    assert len(cluster.sent) == 1 and cluster.sent[0].get("b.pem") == "B"
    assert TASKS.RELOAD_OWED_KEY not in client.keys


def test_a_window_that_stays_busy_leaves_the_debt_recorded_and_a_later_run_carries_it():
    class _AlwaysDirty(_LockRedis):
        def delete(self, key):
            if key == TASKS.RELOAD_DIRTY_KEY:
                return 1  # the flag is raised again as fast as it is claimed
            return super().delete(key)

    client = _AlwaysDirty()
    cluster = _Cluster()
    _job_b_finishes(cluster)
    with _with_redis(client):
        TASKS._request_reload_debounced(cluster.apis, BROKER, LOGGER)

    assert len(cluster.sent) == TASKS.MAX_RELOAD_ROUNDS
    assert TASKS.RELOAD_OWED_KEY in client.keys, "a round that leaves the flag raised owes the push"
    assert TASKS.RELOAD_LOCK_KEY not in client.keys

    # The next run (a job that changed nothing) finds the debt and carries the whole tree.
    cluster.during_send = None
    cluster.sent.clear()
    client.keys.pop(TASKS.RELOAD_DIRTY_KEY, None)
    with _with_redis(client):
        assert TASKS._reload_is_owed(BROKER, LOGGER) is True
        TASKS._request_reload_debounced(cluster.apis, BROKER, LOGGER)
    assert cluster.sent and cluster.sent[-1].get("b.pem") == "B"


def test_a_round_that_stops_before_the_second_send_leaves_the_debt_recorded(monkeypatch):
    """A push of `push-configs` starts between the two sends: the holder stops, and B's file is owed, not dropped."""
    client = _LockRedis()
    cluster = _Cluster()
    _job_b_finishes(cluster)

    def in_flight(*_args, **_kwargs):
        return cluster.b_done  # the push starts once B has asked for its round; job B's own check came before

    monkeypatch.setattr(TASKS, "_push_configs_in_flight", in_flight)
    with _with_redis(client):
        TASKS._request_reload_debounced(cluster.apis, BROKER, LOGGER)

    assert len(cluster.sent) == 1 and "b.pem" not in cluster.sent[0]
    assert TASKS.RELOAD_OWED_KEY in client.keys
    assert TASKS.RELOAD_LOCK_KEY not in client.keys


def test_a_refused_reload_leaves_the_debt_recorded():
    client = _LockRedis()
    cluster = _Cluster()
    _job_b_finishes(cluster)
    cluster.apis.send_to_apis = Mock(return_value=(False, {}))
    with _with_redis(client), pytest.raises(Exception):
        TASKS._request_reload_debounced(cluster.apis, BROKER, LOGGER)

    assert TASKS.RELOAD_OWED_KEY in client.keys
    assert TASKS.RELOAD_LOCK_KEY not in client.keys

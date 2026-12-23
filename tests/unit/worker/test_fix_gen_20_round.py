"""FIX-GEN-20 (review round 48, item 2): a cache round returns a record to plain only on evidence of what the host runs (Rule A).

A put-back of the files is disk only. The host may already serve the newer generation when its reload reply is missing, is not a dict, is empty, or is the
confirmation timeout, so the record stays pending then. It returns to plain when no reload was requested of the host at all, or when the host answered with a
definite refusal (it still runs the previous generation).
"""

from unittest.mock import Mock

import pytest
from test_delivery_guarantees import LOGGER, TASKS
from test_job_cache_recovery import _state
from test_round_state_read_validation import put_back  # noqa: F401

import instance_state

TIMEOUT = {"status": "error", "msg": "reload failed: timed out waiting for new workers"}
DEFINITE = {"status": "error", "msg": "config check failed"}


def _owner_of(root, instance):
    record = instance_state.read_record_checked(instance_state.record_path(root, instance))[0]
    return None if record is None else record.owner


def _armed_round(put_back):  # noqa: F811
    root, instance, sent, _victim, _run = put_back
    _state(root, instance, cache="accepted")
    owner = instance_state.Owner()
    api = Mock(endpoint="http://bw-1:5000")
    TASKS._begin_round([(instance, api)], owner, LOGGER)
    assert _owner_of(root, instance) == str(owner)
    return root, instance, sent, owner, api


@pytest.mark.parametrize("answer", [None, "oops", {}, {"status": "error"}, {"status": "error", "msg": ""}, {"status": "error", "msg": None}, TIMEOUT])
def test_a_put_back_without_a_definite_refusal_leaves_the_record_pending(put_back, answer):  # noqa: F811
    root, instance, sent, owner, api = _armed_round(put_back)
    responses = {} if answer is None else {"bw-1": answer}
    assert TASKS._keep_cache_recovery([(instance, api)], None, None, responses, LOGGER, None, {}, owner) == []
    assert sent, "the cache of the state was put back on the disk"
    assert _owner_of(root, instance) == str(owner), "a missing, odd or unconfirmed reply is not evidence of what the host runs: the record stays pending"
    assert instance_state.confirmed_set(root, instance) is None


def test_a_put_back_after_a_definite_refusal_returns_the_record_to_plain(put_back):  # noqa: F811
    root, instance, sent, owner, api = _armed_round(put_back)
    assert TASKS._keep_cache_recovery([(instance, api)], None, None, {"bw-1": DEFINITE}, LOGGER, None, {}, owner) == []
    assert sent and _owner_of(root, instance) is None
    assert instance_state.confirmed_set(root, instance) is not None


def test_a_put_back_of_a_round_that_requested_no_reload_leaves_the_record_pending(put_back):  # noqa: F811
    root, instance, sent, owner, api = _armed_round(put_back)
    assert TASKS._keep_cache_recovery([(instance, api)], None, None, {}, LOGGER, None, {}, owner) == []
    assert sent and _owner_of(root, instance) == str(owner), "a manual reload takes no lock: that this round asked for none proves nothing"


def test_the_put_back_itself_releases_the_record_only_when_told_the_refusal_was_certain(put_back):  # noqa: F811
    root, instance, sent, owner, api = _armed_round(put_back)
    assert TASKS._put_back_accepted_cache(instance, api, LOGGER, owner=owner) is True
    assert _owner_of(root, instance) == str(owner)
    assert TASKS._put_back_accepted_cache(instance, api, LOGGER, owner=owner, refused=True) is True
    assert _owner_of(root, instance) is None

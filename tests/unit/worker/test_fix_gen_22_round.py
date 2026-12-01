"""FIX-GEN-22 (review round 48, the seventh case): the arming of a fallback destination finds the record whatever the case of the registered hostname.

The `BUNKERWEB_INSTANCES` fallback names a host by `host_of(api)` (`urlsplit(...).hostname`: lower case). A record is filed under the hostname the database gave when the instance was registered
(`instance_key` does not fold the case). A fallback host `bw-1` therefore did not find the record of the registered `BW-1`: it was never armed and the old record stayed plain after a successful reload.
Also pinned here: a late confirmation asks only a host whose answer is the confirmation timeout AND names its generation (a missing answer is never counted).
"""

import pytest
from test_delivery_guarantees import TASKS
from test_job_cache_recovery import Push, _instance, _state

import instance_state
import reload_confirmation


@pytest.fixture(autouse=True)
def _nothing_left_over():
    for slot in (TASKS.take_refusal, TASKS.take_notice):
        slot()
    yield
    for slot in (TASKS.take_refusal, TASKS.take_notice):
        slot()


def test_a_fallback_host_finds_the_record_filed_under_a_differently_cased_hostname(tmp_path, monkeypatch):
    registered = _instance("BW-1")
    push = Push(tmp_path, monkeypatch, [registered])
    del push.apis.bw_instances  # the fallback: the caller carries no rows, the api names the host `bw-1`
    push.responses = {"bw-1": push.responses["BW-1"]}
    _state(push.root, registered, cache="old")
    seen = []
    push.during_send = lambda: seen.append(push.record_pending(registered))
    push.run()
    assert seen == [True], "the record of `BW-1` was pending when the cache was sent to `bw-1`"
    assert push.record_pending(registered), "armed, never promoted: still pending after the confirmed reload"


def test_a_fallback_host_arms_nothing_of_another_host(tmp_path, monkeypatch):
    other = _instance("BW-2")
    push = Push(tmp_path, monkeypatch, [_instance("BW-1")])
    del push.apis.bw_instances
    push.responses = {"bw-1": push.responses["BW-1"]}
    _state(push.root, other, cache="old")
    push.run()
    assert not push.record_pending(other)


def test_the_names_a_destination_is_filed_under_are_found_without_folding_other_hosts(tmp_path):
    root = tmp_path / "accepted"
    for name in ("BW-1", "bw-1", "bw-10", "Bw.Example.COM"):
        _state(root, _instance(name), cache="old")
    assert sorted(instance_state.registered_names(root, "bw-1")) == ["BW-1", "bw-1"]
    assert sorted(instance_state.registered_names(root, "bw.example.com")) == ["Bw.Example.COM", "bw.example.com"]
    assert instance_state.registered_names(root, "unknown") == ["unknown"], "nothing filed: the host itself, as before"


def test_a_late_confirmation_asks_only_a_host_whose_timeout_names_its_generation():
    class Api:
        def __init__(self, host):
            self.endpoint = f"http://{host}:5000"

    apis = [Api("a"), Api("b"), Api("c"), Api("d")]
    timeout = "reload failed: timed out waiting for new workers"
    answers = {
        "a": {"status": "error", "msg": timeout, "generation": "g-a"},
        "b": {"status": "error", "msg": timeout},  # no generation: nothing to ask about
        "c": {"status": "error", "msg": "config check failed", "generation": "g-c"},  # a refusal: not the confirmation timeout, so never asked
        # "d": no answer at all
    }
    asked = []
    late = reload_confirmation.hosts_confirmed_late(apis, answers, probe=lambda api, generation, budget=None: asked.append(generation) or True, wait=0, poll=0)
    assert asked == ["g-a"] and late == ["a"]

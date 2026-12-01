"""A reload that did not CONFIRM in time is not a refused configuration.

`POST /reload` (api.lua) answers 500 in two very different cases: `config check failed: ...` (nginx -t refused the
configuration, the operator has to fix it) and `reload failed: timed out waiting for new workers after Ns` (nginx took
the new configuration, its new workers were merely slow to publish readiness). Both used to land in the failover
banner as "creates a configuration error on NGINX ... fell back to the last working one", and push-configs answered
both with a restore, i.e. a second reload that rolled a valid configuration back.
"""

import pytest

from reload_outcome import failover_is_unconfirmed, is_unconfirmed_reply, reload_applied_but_unconfirmed

TIMEOUT = "reload failed: timed out waiting for new workers after 20s"
REFUSED = 'config check failed: nginx: [emerg] unknown directive "bogus"'
INIT_FAILED = "reload failed: initialization did not confirm readiness"
OK = {"status": "success", "msg": "reload successful"}
SLOW = {"status": "error", "msg": TIMEOUT}
BAD = {"status": "error", "msg": REFUSED}
BUSY = {"status": "error", "msg": "a configuration swap is still in progress"}


@pytest.mark.parametrize("seconds", [10, 20, 25])
def test_the_timeout_reply_is_recognised_whatever_its_number(seconds):
    assert is_unconfirmed_reply(f"reload failed: timed out waiting for new workers after {seconds}s")


@pytest.mark.parametrize("message", [REFUSED, INIT_FAILED, "reload failed: can't create reload marker: x", "", "err = Operation not permitted"])
def test_every_other_failure_stays_a_failure(message):
    assert not is_unconfirmed_reply(message)


def test_the_banner_state_is_unconfirmed_only_when_every_host_timed_out():
    assert failover_is_unconfirmed(f"bw-1 - {TIMEOUT}")
    assert failover_is_unconfirmed(f"bw-1 - {TIMEOUT}\nbw-2 - {TIMEOUT}")
    assert not failover_is_unconfirmed(f"bw-1 - {TIMEOUT}\nbw-2 - {REFUSED}")
    assert not failover_is_unconfirmed(f"bw-1 - {REFUSED}\n  nginx: configuration file test failed")


@pytest.mark.parametrize("text", ["", "   ", "free text that is not in the stored format"])
def test_an_empty_or_unparseable_state_is_not_unconfirmed(text):
    # A legacy entry is carried verbatim: never guess that it was only a slow reload.
    assert not failover_is_unconfirmed(text)


def test_a_slow_reload_is_applied_but_unconfirmed():
    assert reload_applied_but_unconfirmed({"bw-1": SLOW}, 1)
    assert reload_applied_but_unconfirmed({"bw-1": OK, "bw-2": SLOW}, 2)


@pytest.mark.parametrize(
    "responses, instances",
    [
        ({"bw-1": BAD}, 1),  # nginx refused it: restore is right
        ({"bw-1": SLOW, "bw-2": BAD}, 2),  # one real refusal is enough to restore
        ({"bw-1": SLOW}, 2),  # the other instance never answered: nothing is known about it
        ({"bw-1": SLOW, "bw-2": BUSY}, 2),  # busy gives no verdict either
        ({"bw-1": OK}, 1),  # nothing failed
        ({}, 1),
    ],
)
def test_anything_else_keeps_the_restore(responses, instances):
    assert not reload_applied_but_unconfirmed(responses, instances)


NOT_ATTEMPTED = {"status": "error", "msg": "reload not attempted: the `timeout` command is not installed"}


def test_a_slow_host_next_to_a_host_that_never_attempted_its_reload_is_still_unconfirmed():
    assert reload_applied_but_unconfirmed({"bw-1": NOT_ATTEMPTED, "bw-2": SLOW}, 2)
    assert not reload_applied_but_unconfirmed({"bw-1": NOT_ATTEMPTED, "bw-2": BAD}, 2)
    assert not reload_applied_but_unconfirmed({"bw-1": NOT_ATTEMPTED}, 1), "nothing was slow"


def test_the_banner_state_is_deferred_when_a_host_never_attempted_and_nothing_was_refused():
    from reload_outcome import failover_is_deferred

    assert failover_is_deferred(f"bw-1 - {NOT_ATTEMPTED['msg']}")
    assert failover_is_deferred(f"bw-1 - {NOT_ATTEMPTED['msg']}\nbw-2 - {TIMEOUT}")
    assert not failover_is_deferred(f"bw-1 - {TIMEOUT}"), "a pure timeout keeps its own wording"
    assert not failover_is_deferred(f"bw-1 - {NOT_ATTEMPTED['msg']}\nbw-2 - {REFUSED}")
    assert not failover_is_deferred("free text that is not in the stored format")
    assert not failover_is_deferred("")


def test_the_reasons_of_deferred_hosts_are_named_per_host():
    from reload_outcome import not_attempted_reasons

    assert not_attempted_reasons({"bw-1": NOT_ATTEMPTED, "bw-2": OK, "bw-3": BAD}) == f"bw-1: {NOT_ATTEMPTED['msg']}"
    assert not_attempted_reasons({"bw-1": OK}) == ""
    assert not_attempted_reasons(None) == ""

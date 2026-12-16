"""BW-2896: what the scheduler records, per instance, after each reload round.

``main()`` is driven over the fakes of ``test_main_loop.py``. The scheduler hands ``Database.record_reload_outcome``
one ``{key: message or None}`` map per round, with ``fleet=True``:

* a key per instance (its hostname as the database holds it): ``None`` when it took the reload, its full answer when it
  refused it (a multi-line ``nginx -t`` answer is kept whole, first line included);
* ``(scheduler)``: the retry state with no single owner (the generation failed, an instance was busy or silent, none
  is listed), or ``None`` when the round ran and nothing is pending.

An instance that was busy or did not answer has no verdict and is not in the map: it keeps its previous entry.

The first group is the QAR Q3 characterization (a rejected reload keeps the last working configuration): it must stay
green whatever happens to the recording.
"""

import logging

import pytest

import test_main_loop
import test_reload_confirmation
from reload_outcome import SCHEDULER_HOST, RELOAD_MESSAGE_LIMIT, parse_failover_message
from scheduler_fakes import instance
from test_main_loop import answer, reloads
from test_reload_confirmation import RELOADING, UNCONFIRMED, health_states

# The loop harness and its helpers live in test_main_loop.py / test_reload_confirmation.py; aliases keep pytest finding the fixtures.
drive = test_main_loop.drive
no_real_sleep = test_reload_confirmation.no_real_sleep
no_wait = test_reload_confirmation.no_wait

CONFIG_CHECK = (
    'config check failed: nginx: [emerg] unknown directive "bogus" in /etc/nginx/a.conf:3\nnginx: configuration file /etc/nginx/nginx.conf test failed'
)
HEADER = "The configuration could not be confirmed on every instance. Retrying in 30s (failed attempt 1), check the scheduler's logs for the cause."


def recorded(drive):
    """Every ``(results, fleet)`` the scheduler handed to ``record_reload_outcome``, in order."""
    return [(c[1], c[2]) for c in drive.db.calls if c[0] == "record_reload_outcome"]


def last_state(drive):
    metadata = drive.db.metadata
    text = metadata.get("failover_message") or ""
    return bool(metadata.get("failover")), (parse_failover_message(text) if text else {})


def with_failover_backup(drive):
    for sub in ("config", "custom_configs", "cache"):
        (drive.sandbox.FAILOVER_PATH / sub).mkdir(parents=True, exist_ok=True)


# --- Q3: a rejected reload keeps the last working configuration (characterization, green before and after) -----------


@pytest.mark.parametrize("recording", ["works", "raises", "returns_an_error"])
def test_q3_a_config_check_failure_restores_the_last_working_configuration_whatever_the_recording_does(drive, monkeypatch, recording):
    if recording == "raises":
        drive.db.record_reload_outcome_raises = RuntimeError("db busy")
        original = drive.db.set_metadata
        monkeypatch.setattr(drive.db, "set_metadata", lambda data: (_ for _ in ()).throw(RuntimeError("db busy")) if "failover" in data else original(data))
    elif recording == "returns_an_error":
        drive.db.record_reload_outcome_result = "boom"
        drive.db.set_metadata_result = "boom"
    sent = []
    monkeypatch.setattr(drive.main, "send_file_to_bunkerweb", lambda path, endpoint, *a, **k: sent.append((path, endpoint)))
    answer(drive, "error", CONFIG_CHECK)
    with_failover_backup(drive)

    drive.run()

    failover = drive.sandbox.FAILOVER_PATH
    restored = [s for s in sent if str(s[0]).startswith(str(failover))]
    assert sorted(restored, key=str) == sorted(
        [(failover / "config", "/confs"), (failover / "cache", "/cache"), (failover / "custom_configs", "/custom_configs")], key=str
    )
    assert len(reloads(drive)) == 3  # pre-push, main publication, then the reload that carries the restored configuration
    assert reloads(drive)[-1][1] == "/reload?test=yes"
    assert ("update_instance", "bw1", "failover") in drive.db.calls
    assert drive.backups == 0  # the rejected configuration is never backed up as the last working one


# --- what each answer records ------------------------------------------------------------------------------------


def test_an_accepted_reload_clears_the_instance_and_the_scheduler_entry(drive):
    drive.db.metadata.update(failover=True, failover_message="bw1 - old refusal")
    answer(drive, "success", "")
    drive.run()
    assert recorded(drive)[0] == ({"bw1": None, SCHEDULER_HOST: None}, True)
    assert last_state(drive) == (False, {})


def test_an_unconfirmed_reload_is_recorded_for_the_instance_and_pends_the_generation(drive, monkeypatch, no_wait):
    drive.sched.reload_answer = (True, dict(UNCONFIRMED))
    health_states(drive, monkeypatch, RELOADING)
    drive.run()
    results, fleet = recorded(drive)[0]
    assert fleet is True
    assert results["bw1"].startswith("the reload was signalled but not confirmed (the instance is still ")
    assert "still reloading" in results["bw1"]
    assert results[SCHEDULER_HOST].splitlines()[0] == HEADER


def test_a_config_check_refusal_keeps_the_whole_multi_line_answer_including_its_first_line(drive):
    """The old text dropped the first line of a multi-line answer: only the generic last nginx line was left."""
    answer(drive, "error", CONFIG_CHECK)
    drive.run()
    results, fleet = recorded(drive)[0]
    assert results == {"bw1": CONFIG_CHECK, SCHEDULER_HOST: None} and fleet is True
    assert "unknown directive" in results["bw1"].splitlines()[0]
    assert ("update_instance", "bw1", "failover") in drive.db.calls
    assert last_state(drive) == (True, {"bw1": CONFIG_CHECK})


def test_a_failed_initialisation_is_recorded_whole_and_pends_the_generation(drive):
    answer(drive, "error", "reload failed: nginx did not start\nsecond line")
    drive.run()
    results, _ = recorded(drive)[0]
    assert results["bw1"] == "reload failed: nginx did not start\nsecond line"
    assert results[SCHEDULER_HOST].splitlines()[0] == HEADER


def test_another_error_with_a_message_is_recorded_for_the_instance(drive):
    answer(drive, "error", "connection refused")
    drive.run()
    results, _ = recorded(drive)[0]
    assert results["bw1"] == "connection refused"


def test_an_error_answer_without_a_message_is_recorded_with_the_generic_text(drive):
    drive.sched.reload_answer = (False, {"bw1": {"status": "error"}})
    drive.run()
    assert recorded(drive)[0][0]["bw1"] == "couldn't get message"


def test_a_busy_instance_has_no_verdict_it_is_only_a_scheduler_note(drive):
    drive.db.metadata.update(failover=True, failover_message="bw1 - earlier refusal")
    answer(drive, "error", "a reload is in progress (12s)")
    drive.run()
    results, _ = recorded(drive)[0]
    assert "bw1" not in results
    assert results[SCHEDULER_HOST].splitlines() == [HEADER, "bw1:5000 - a reload is in progress (12s)"]
    assert last_state(drive)[1]["bw1"] == "earlier refusal"  # the previous entry survives


def test_an_instance_that_did_not_answer_is_only_a_scheduler_note(drive):
    drive.sched.reload_answer = (False, {})
    drive.run()
    results, _ = recorded(drive)[0]
    assert "bw1" not in results
    assert results[SCHEDULER_HOST].splitlines() == [HEADER, "bw1:5000 - couldn't get message"]


def test_one_instance_refusing_and_one_accepting_are_recorded_apart(drive):
    drive.db.instances = [instance("bw1"), instance("bw2")]
    drive.sched.reload_answer = (
        False,
        {"bw1": {"status": "success", "msg": "", "confirmed": True}, "bw2": {"status": "error", "msg": CONFIG_CHECK}},
    )
    drive.run()
    assert recorded(drive)[0] == ({"bw1": None, "bw2": CONFIG_CHECK, SCHEDULER_HOST: None}, True)
    assert last_state(drive) == (True, {"bw2": CONFIG_CHECK})


def test_the_instance_key_is_the_database_hostname_not_the_lowercased_response_key(drive):
    drive.db.instances = [instance("BW1")]
    drive.sched.reload_answer = (False, {"bw1": {"status": "error", "msg": CONFIG_CHECK}})
    drive.run()
    assert "BW1" in recorded(drive)[0][0] and "bw1" not in recorded(drive)[0][0]
    assert last_state(drive)[1] == {"bw1": CONFIG_CHECK}  # the store normalizes it


def test_a_failed_generation_with_no_instance_involved_is_a_scheduler_entry_alone(drive):
    drive.render_ok = False
    drive.run()
    assert recorded(drive)[0] == ({SCHEDULER_HOST: HEADER}, True)
    assert last_state(drive) == (True, {SCHEDULER_HOST: HEADER})


def test_a_long_answer_is_cut_before_it_is_stored(drive):
    answer(drive, "error", "config check failed: " + "x" * (RELOAD_MESSAGE_LIMIT * 3))
    drive.run()
    stored = recorded(drive)[0][0]["bw1"]
    assert stored.startswith("config check failed: x") and stored.endswith("... (truncated)")
    assert len(stored) < RELOAD_MESSAGE_LIMIT + 32


def test_a_failed_round_with_no_line_to_show_still_raises_the_flag(drive, monkeypatch):
    """The flag was `not success or bool(message)`: a round that failed without any host or note keeps raising it."""
    drive.sched.reload_answer = (False, {})
    drive.db.instances = [instance("bw1")]
    monkeypatch.setattr(
        drive.main,
        "publish_configuration",
        lambda env, publication: publication.update(
            {"success": False, "responses": {}, "unconfirmed": {}, "generation_failed": False, "rendered": True, "recipients": {}}
        ),
    )
    drive.run()
    results, _ = recorded(drive)[0]
    assert results[SCHEDULER_HOST] == "the pending configuration has not been confirmed on any instance"


# --- no usable instance, and the rounds that follow ------------------------------------------------------------


def test_no_usable_instance_leaves_the_stored_map_alone(drive):
    drive.db.instances = []
    drive.db.metadata.update(failover=True, failover_message="bw2 - config check failed: invalid directive")
    drive.run()
    assert recorded(drive) == []
    assert last_state(drive) == (True, {"bw2": "config check failed: invalid directive"})


def test_no_usable_instance_and_nothing_pending_records_nothing(drive):
    drive.db.instances = []
    drive.run()
    assert recorded(drive) == []
    assert last_state(drive) == (False, {})


def test_no_usable_instance_after_a_failed_generation_records_the_scheduler_note(drive, monkeypatch):
    drive.iterations = 2
    drive.sched.reload_answer = (False, {})
    clock = iter(range(0, 10**7, 1000))
    monkeypatch.setattr(drive.main, "monotonic", lambda: next(clock))
    drive.on_iteration[1] = lambda: setattr(drive.db, "instances", [])
    drive.run()
    notes = [results[SCHEDULER_HOST] for results, _ in recorded(drive) if SCHEDULER_HOST in results]
    assert any("no BunkerWeb instance is listed, the pending configuration reached none" in note for note in notes)
    assert last_state(drive)[0] is True


def test_a_success_after_a_failure_clears_the_instance_and_the_scheduler_entry(drive, monkeypatch):
    drive.iterations = 2
    answer(drive, "error", "reload failed: nginx did not start")
    clock = iter(range(0, 10**7, 1000))
    monkeypatch.setattr(drive.main, "monotonic", lambda: next(clock))
    states = []

    def repair():
        states.append(last_state(drive))
        answer(drive, "success", "")
        drive.db.metadata["plugins_config_changed"] = ["antibot"]

    drive.on_iteration[1] = repair
    drive.run()
    assert states[0][0] is True and set(states[0][1]) == {"bw1", SCHEDULER_HOST}
    assert recorded(drive)[-1] == ({"bw1": None, SCHEDULER_HOST: None}, True)
    assert last_state(drive) == (False, {})


# --- the recording never stops the scheduler -------------------------------------------------------------------


@pytest.mark.parametrize("failure", ["raises", "returns_an_error", "read_only"])
def test_a_recording_failure_is_logged_and_the_round_goes_on(drive, caplog, failure):
    if failure == "raises":
        drive.db.record_reload_outcome_raises = RuntimeError("db busy")
    elif failure == "returns_an_error":
        drive.db.record_reload_outcome_result = "boom"
    else:
        drive.db.record_reload_outcome_result = "The database is read-only, the changes will not be saved"
    with caplog.at_level(logging.DEBUG):
        drive.run()
    assert "Successfully reloaded bunkerweb" in caplog.text
    if failure == "read_only":
        assert "Error while recording the reload outcome" not in caplog.text
    else:
        assert "Error while recording the reload outcome" in caplog.text
        assert "db busy" in caplog.text or "boom" in caplog.text

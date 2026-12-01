"""What the run row of a full push says when a recovery copy was not kept, and when a refusal used to leave no reason (BW-2719, BW-2720).

BW-2719: the reload was confirmed but the recovery copy of an instance could not be built. The run stays a success, the older copy is still deleted (it predates the
generation just confirmed), and one line, handed to the worker through `instance_state.note_notice`, says which instances hold no copy, why, and what it means.
BW-2720: refusals whose line only reached the worker log (`Job exited with code 2` on the run row): a capture that holds links, an instance whose configuration could not
be prepared, an exception while publishing, and a restore that refused planted links.
"""

import errno

import pytest
from test_publication_exception import _flow, _run_main_flow
from test_snapshot_all_kinds import NOT_ATTEMPTED, OK
from test_state_read_validation import Archives

import instance_state

BAD = {"status": "error", "msg": "config check failed"}


def _notice():
    return getattr(instance_state, "take_notice", lambda: None)()


@pytest.fixture(autouse=True)
def _nothing_left_over():
    instance_state.take_refusal()
    _notice()
    yield
    instance_state.take_refusal()
    _notice()


def _plant_in_the_capture(push, tmp_path, action, hosts=("bw-1", "bw-2")):
    """Between the send and the promotion (the reload is the step in between): something touches the capture."""
    victim = tmp_path / "victim"
    victim.mkdir(exist_ok=True)
    (victim / "secret.txt").write_text("BAIT")

    def trigger(caller):
        action(push.capture_dir, victim)
        return True, {host: OK for host in hosts}

    push._trigger_reload = trigger


def _kept(push, instance):
    return push._confirmed_set(instance) is not None


# ── item 1: the recovery copy of an instance was not kept ─────────────────────────────────────────────────────────────


def test_one_instance_whose_copy_cannot_be_built_is_named_and_the_run_stays_a_success(tmp_path):
    push, _fleet, instances, states = _flow(tmp_path)
    real = push._install_set

    def install(staging, final, instance, kinds, source, not_held=(), pinned=None):
        if instance["hostname"] == "bw-2":
            raise instance_state.CaptureChanged(
                errno.EINVAL, "/var/lib/bunkerweb/accepted/.capture-1/shared/cache changed after it was sent, so it is not kept"
            )
        return real(staging, final, instance, kinds, source, not_held, pinned=pinned)

    push._install_set = install
    assert _run_main_flow(push, tmp_path, instances, states) == 0, "the exit code is unchanged"
    assert _notice() == (
        "The configuration was applied, but the recovery copy of bw-2 could not be kept (the capture changed after it was sent). "
        "If a later reload is refused, there is nothing to put back on bw-2 until the next successful push"
    )
    push.acknowledge_changes.assert_called_once()
    assert _kept(push, instances[0]) and not _kept(push, instances[1]), "the older copy of the instance that failed is still deleted"
    assert instance_state.take_refusal() is None


def test_both_instances_are_named_with_the_cause_of_the_first_failure_when_a_link_was_planted_in_the_capture(tmp_path):
    push, _fleet, instances, states = _flow(tmp_path)
    _plant_in_the_capture(push, tmp_path, lambda capture, victim: (capture / "shared" / "cache" / "evil").symlink_to(victim))
    assert _run_main_flow(push, tmp_path, instances, states) == 0
    line = _notice()
    assert line is not None and "\n" not in line
    assert line.startswith("The configuration was applied, but the recovery copy of bw-1, bw-2 could not be kept (")
    assert "the capture held links that leave it or entries that are not regular files: cache/evil" in line
    assert line.endswith("If a later reload is refused, there is nothing to put back on bw-1, bw-2 until the next successful push")
    assert "/var/lib" not in line and "victim" not in line and str(tmp_path) not in line, "no absolute path in the line"
    push.acknowledge_changes.assert_called_once()
    assert not _kept(push, instances[0]) and not _kept(push, instances[1])


def test_a_capture_written_to_after_it_was_sent_is_said_to_have_changed(tmp_path):
    push, _fleet, instances, states = _flow(tmp_path)
    _with_real_archives(push)  # the digest of what was sent is recorded by the real archive, which the fake fleet does not build
    _plant_in_the_capture(push, tmp_path, lambda capture, victim: (capture / "shared" / "cache" / "cache.txt").write_text("REWRITTEN"))
    assert _run_main_flow(push, tmp_path, instances, states) == 0
    line = _notice()
    assert line is not None and "(the capture changed after it was sent)" in line
    assert "recovery copy of bw-1, bw-2 could not be kept" in line


def test_a_state_lock_that_cannot_be_taken_is_named_for_every_instance(tmp_path):
    push, _fleet, instances, states = _flow(tmp_path)

    def busy(root):
        raise push.instance_state.StateLockError("/var/lib/bunkerweb/accepted.lock is still held after 30s")

    real = push.instance_state.state_lock
    push.instance_state.state_lock = busy
    try:
        assert _run_main_flow(push, tmp_path, instances, states) == 0
    finally:
        push.instance_state.state_lock = real
    line = _notice()
    assert line is not None and "recovery copy of bw-1, bw-2 could not be kept (the lock was still held when the wait ran out)" in line


def test_a_large_fleet_names_five_and_the_line_is_bounded(tmp_path):
    hosts = tuple(f"bw-{n}-" + "x" * 40 for n in range(30))
    push, _fleet, instances, states = _flow(tmp_path, hosts=hosts)
    _plant_in_the_capture(push, tmp_path, lambda capture, victim: (capture / "shared" / "cache" / "evil").symlink_to(victim), hosts)
    assert _run_main_flow(push, tmp_path, instances, states) == 0
    line = _notice()
    assert line is not None and "and 25 more" in line and len(line) <= instance_state.REFUSAL_MAX_LENGTH


def test_every_copy_kept_stores_no_notice(tmp_path):
    push, _fleet, instances, states = _flow(tmp_path)
    assert _run_main_flow(push, tmp_path, instances, states) == 0
    assert _notice() is None and instance_state.take_refusal() is None
    assert _kept(push, instances[0]) and _kept(push, instances[1])


def test_a_notice_left_by_one_run_does_not_reach_the_next(tmp_path):
    """The slot is module state: a run that ends without the worker taking it (a crash, a test) must not give its line to the following run."""
    push, _fleet, instances, states = _flow(tmp_path)
    _plant_in_the_capture(push, tmp_path, lambda capture, victim: (capture / "shared" / "cache" / "evil").symlink_to(victim))
    _run_main_flow(push, tmp_path, instances, states)
    assert _notice() is not None
    assert _notice() is None, "taking it forgets it"


# ── item 2a: a push refused because the capture holds links ───────────────────────────────────────────────────────────


def _with_real_archives(push):
    sent = {}
    push._build_api_caller = lambda instances, hostnames=None: Archives(sent, instances)
    return sent


def test_a_capture_that_holds_a_link_stores_the_line_the_worker_logged(tmp_path):
    push, _fleet, instances, states = _flow(tmp_path)
    _with_real_archives(push)
    victim = tmp_path / "victim"
    victim.mkdir()
    (push.CACHE_PATH / "evil").symlink_to(victim)
    assert _run_main_flow(push, tmp_path, instances, states) == 2, "the exit code is unchanged"
    line = instance_state.take_refusal()
    assert line == (
        "The recovery copy of this push holds links that leave their directory or entries that are not regular files: cache/evil. They were not sent"
    )
    assert line in [call.args[0] for call in push.LOGGER.warning.call_args_list], "the line the worker logged"
    push.acknowledge_changes.assert_not_called()


# ── item 2b: an instance whose configuration could not be prepared ────────────────────────────────────────────────────


def test_an_instance_whose_configuration_cannot_be_prepared_stores_the_line_the_worker_logged(tmp_path):
    push, _fleet, instances, states = _flow(tmp_path)
    real = push._config_with_api_token
    failures = []

    def config(data, token):
        if token == "token-bw-2" and not failures:
            failures.append(1)
            links = instance_state.CaptureHoldsLinks(
                errno.EINVAL, "nginx/bw-2 holds links that leave it or entries that are not regular files, so it is not sent: nginx/variables.env"
            )
            links.names = ("nginx/variables.env",)
            raise links
        return real(data, token)

    push._config_with_api_token = config
    assert _run_main_flow(push, tmp_path, instances, states) == 2
    line = instance_state.take_refusal()
    assert line is not None and "\n" not in line
    assert line == (
        "Failed to prepare instance-specific configuration for bw-2: the capture held links that leave it or entries that are not regular files: nginx/variables.env"
    )
    assert any("nginx/bw-2 holds links" in call.args[0] for call in push.LOGGER.error.call_args_list), "the log keeps the exception as it is"


def test_the_member_names_of_a_capture_are_read_only_from_the_workers_own_type():
    """FIX-REASON-10: a class that only shares the name `CaptureHoldsLinks` gets the fallback, whatever `names` it carries."""
    marker = "MARKER-CHOSEN-BY-THE-EXCEPTION"
    foreign = type("CaptureHoldsLinks", (OSError,), {})(errno.EINVAL, "raw message")
    foreign.names = (marker,)
    assert instance_state.row_cause(foreign) == "CaptureHoldsLinks (EINVAL)"
    assert marker not in instance_state.keep_failure_cause(foreign)
    plain = type("CaptureHoldsLinks", (RuntimeError,), {})("raw message")
    plain.names = (marker,)
    assert instance_state.row_cause(plain) == "CaptureHoldsLinks"
    own = instance_state.CaptureHoldsLinks(errno.EINVAL, "raw message")
    own.names = ("cache/evil",)
    assert instance_state.row_cause(own) == "the capture held links that leave it or entries that are not regular files: cache/evil"
    sub = type("Sub", (instance_state.CaptureHoldsLinks,), {})(errno.EINVAL, "raw message")
    sub.names = ("cache/evil",)
    assert instance_state.row_cause(sub).endswith(": cache/evil")


def test_the_undo_after_a_failed_push_does_not_replace_the_reason_of_the_failure(tmp_path):
    """The put-back that follows a failed push logs its own lines; the reason of the run stays the one of the failure."""
    push, _fleet, instances, states = _flow(tmp_path)
    real = push._config_with_api_token

    def config(data, token):
        if token == "token-bw-2":
            raise OSError(errno.EINVAL, "cannot prepare")
        return real(data, token)

    push._config_with_api_token = config
    assert _run_main_flow(push, tmp_path, instances, states) == 2
    assert instance_state.take_refusal() == (
        "Failed to prepare instance-specific configuration for bw-2: OSError (EINVAL)"
    ), "the undo failed to prepare bw-2 again, and that is not the reason of the run"


# ── item 2c: an exception while the capture is copied or published ────────────────────────────────────────────────────


def test_an_exception_while_publishing_stores_the_line_the_worker_logged(tmp_path):
    push, fleet, instances, states = _flow(tmp_path)
    fleet.raise_endpoints = {"/plugins"}
    assert _run_main_flow(push, tmp_path, instances, states) == 2
    assert instance_state.take_refusal() == "Publishing the configuration failed: OSError"
    assert any("Publishing the configuration raised OSError: cannot build the archive of /plugins" in str(call) for call in push.LOGGER.error.call_args_list)


# ── item 2d: a restore that refuses planted links ─────────────────────────────────────────────────────────────────────


def test_a_restore_that_refuses_planted_links_says_so_in_the_reload_summary(tmp_path):
    push, _fleet, instances, states = _flow(tmp_path)
    sent = _with_real_archives(push)
    victim = tmp_path / "victim"
    victim.mkdir()
    (states["bw-1"] / "cache" / "evil").symlink_to(victim)
    calls = []

    def trigger(caller):
        calls.append(1)
        answers = {"bw-1": BAD, "bw-2": BAD} if len(calls) == 1 else {"bw-1": OK, "bw-2": OK}
        return all(a["status"] == "success" for a in answers.values()), answers

    push._trigger_reload = trigger
    assert _run_main_flow(push, tmp_path, instances, states) == 2
    line = instance_state.take_refusal()
    assert line is not None and "\n" not in line
    assert line.startswith("The reload failed on at least one instance.")
    assert "put back and reloaded on bw-2" in line
    assert "The recovery copy of bw-1 held links or entries that are not regular files, which were not sent." in line
    assert line.index("On bw-1 the last accepted files could not be put back") < line.index("The recovery copy of bw-1 held links")
    assert line.endswith("The change stays pending")
    assert "victim" not in line and b"BAIT" not in b"".join(str(v).encode() for v in sent.values())


def test_the_summary_names_only_the_instances_whose_copy_held_links():
    line = instance_state.reload_refusal_line(["bw-2"], ["bw-1"], linked=["bw-1"])
    assert "The recovery copy of bw-1 held links" in line and "bw-2 held links" not in line
    assert instance_state.reload_refusal_line(["bw-2"], ["bw-1"]) == instance_state.reload_refusal_line(["bw-2"], ["bw-1"], linked=[])
    many = instance_state.reload_refusal_line([], [f"bw-{n}" for n in range(8)], linked=[f"bw-{n}" for n in range(8)])
    assert "The recovery copy of bw-0, bw-1, bw-2, bw-3, bw-4 and 3 more held links" in many and "bw-5" not in many, "at most five names"


def test_a_restore_without_planted_links_adds_nothing(tmp_path):
    push, _fleet, instances, states = _flow(tmp_path)
    calls = []

    def trigger(caller):
        calls.append(1)
        answers = {"bw-1": BAD, "bw-2": BAD} if len(calls) == 1 else {"bw-1": OK, "bw-2": OK}
        return all(a["status"] == "success" for a in answers.values()), answers

    push._trigger_reload = trigger
    assert _run_main_flow(push, tmp_path, instances, states) == 2
    assert "held links" not in instance_state.take_refusal()


def test_the_cause_of_a_failure_carries_no_absolute_path_and_stays_on_one_line():
    cause = instance_state.keep_failure_cause(
        OSError(errno.ENOSPC, "No space left on device: '/var/lib/bunkerweb/accepted/instances/x.new/cache'\nsecond line")
    )
    assert cause == "OSError (ENOSPC)" and "/var" not in cause and "\n" not in cause
    assert len(instance_state.keep_failure_cause(RuntimeError("x" * 500))) <= 120


def test_a_capture_that_cannot_be_opened_for_the_promotion_names_every_instance(tmp_path, monkeypatch):
    push, _fleet, instances, states = _flow(tmp_path)
    real = push.instance_state.StateTree.open_capture
    calls = []

    def open_capture(capture):
        calls.append(1)
        if len(calls) > 1:  # the push opened it once; the promotion opens it again
            raise OSError(errno.ELOOP, "the capture is a link")
        return real(capture)

    monkeypatch.setattr(push.instance_state, "capture_tree", lambda capture: None)
    monkeypatch.setattr(push.instance_state.StateTree, "open_capture", staticmethod(open_capture))
    assert _run_main_flow(push, tmp_path, instances, states) == 0, "the exception is still caught by the caller, which logs it"
    line = _notice()
    assert line is not None and "recovery copy of bw-1, bw-2 could not be kept (OSError (ELOOP))" in line


def test_a_put_back_on_the_hosts_that_never_attempted_their_reload_does_not_become_the_reason_of_the_run(tmp_path):
    """Its lines (here: the configuration of bw-2 cannot be prepared for the put-back) are in the log; the run still ends 2 with no reason of its own."""
    push, _fleet, instances, states = _flow(tmp_path)
    real = push._config_with_api_token
    broken = []

    def trigger(caller):
        broken.append(1)  # the push itself went well; only the put-back that follows cannot prepare bw-2
        return False, {"bw-1": OK, "bw-2": NOT_ATTEMPTED}

    def config(data, token):
        if broken and token == "token-bw-2":
            raise OSError(errno.EINVAL, "cannot prepare")
        return real(data, token)

    push._trigger_reload = trigger
    push._config_with_api_token = config
    assert _run_main_flow(push, tmp_path, instances, states) == 2
    assert any("Failed to prepare instance-specific configuration for bw-2" in str(call) for call in push.LOGGER.error.call_args_list)
    assert instance_state.take_refusal() is None

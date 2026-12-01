"""No exception text reaches a run row from a full push (FIX-REASON-7, item 1).

The worker log keeps the raw exception. The text stored on the row of the run (`instance_state.note_refusal` / `note_notice`, shown by the web UI and the API) is built
from fixed sentences, hostnames, a closed list of causes, member names relative to a capture (bounded and escaped) and, for anything else, the type name and the `errno`
name. A path or a `key=value` marker in an exception message never gets there.
"""

import ast
import errno
from pathlib import Path

import pytest
from test_publication_exception import _flow, _run_main_flow
from test_recovery_copy_notice import _plant_in_the_capture, _with_real_archives
from test_refusal_reasons import _errors, _link_cache_directory, _startup_over

import instance_state

NASTY = "/home/secret/keys/tls.key password=hunter2 token=abc\nsecond line"
ROOT = Path(__file__).resolve().parents[3]


def _no_leak(text, tmp_path=None):
    for bad in ("/home/secret", "hunter2", "token=abc", "second line", "\n", "tls.key"):
        assert bad not in text, (bad, text)
    if tmp_path is not None:
        assert str(tmp_path) not in text, text


def _logged(push, level, needle):
    return [str(call.args[0]) for call in getattr(push.LOGGER, level).call_args_list if needle in str(call.args[0])]


@pytest.fixture(autouse=True)
def _nothing_left_over():
    for take in (instance_state.take_refusal, getattr(instance_state, "take_notice", lambda: None)):
        take()
    yield
    for take in (instance_state.take_refusal, getattr(instance_state, "take_notice", lambda: None)):
        take()


# ── the stored lines, one by one ──────────────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "exc, expected",
    [(OSError(errno.EACCES, NASTY, "/home/secret/keys/tls.key"), "PermissionError (EACCES)"), (ValueError(NASTY), "ValueError")],
)
def test_a_configuration_that_cannot_be_prepared_stores_the_type_and_the_errno_name(tmp_path, exc, expected):
    push, _fleet, instances, states = _flow(tmp_path)
    real = push._config_with_api_token

    def config(data, token):
        if token == "token-bw-2":
            raise exc
        return real(data, token)

    push._config_with_api_token = config
    assert _run_main_flow(push, tmp_path, instances, states) == 2
    row = instance_state.take_refusal()
    assert row == f"Failed to prepare instance-specific configuration for bw-2: {expected}"
    _no_leak(row)
    assert any("hunter2" in line for line in _logged(push, "error", "Failed to prepare")), "the worker log keeps the raw exception"


def test_an_exception_while_publishing_stores_the_type_only(tmp_path):
    push, _fleet, instances, states = _flow(tmp_path)

    def broken(*_args, **_kwargs):
        raise OSError(errno.EIO, NASTY, "/home/secret/keys/tls.key")

    push._push_captured = broken
    assert _run_main_flow(push, tmp_path, instances, states) == 2
    row = instance_state.take_refusal()
    assert row == "Publishing the configuration failed: OSError (EIO)"
    _no_leak(row)
    assert any("hunter2" in line for line in _logged(push, "error", "Publishing the configuration raised")), "the worker log keeps the raw exception"


def test_a_copy_that_cannot_be_kept_for_an_unknown_reason_stores_the_type_and_the_errno_name(tmp_path):
    push, _fleet, instances, states = _flow(tmp_path)
    real = push._install_set

    def install(staging, final, instance, kinds, source, not_held=(), pinned=None):
        if instance["hostname"] == "bw-2":
            raise OSError(errno.EIO, NASTY, "/home/secret/keys/tls.key")
        return real(staging, final, instance, kinds, source, not_held, pinned=pinned)

    push._install_set = install
    assert _run_main_flow(push, tmp_path, instances, states) == 0
    row = instance_state.take_notice()
    assert row is not None and "recovery copy of bw-2 could not be kept (OSError (EIO))" in row
    _no_leak(row)


def test_a_state_lock_message_is_never_stored(tmp_path):
    push, _fleet, instances, states = _flow(tmp_path)

    def busy(root):
        raise push.instance_state.StateLockError(f"{root}.lock is still held after 30s")

    real = push.instance_state.state_lock
    push.instance_state.state_lock = busy
    try:
        assert _run_main_flow(push, tmp_path, instances, states) == 0
    finally:
        push.instance_state.state_lock = real
    row = instance_state.take_notice()
    assert row is not None and "(the lock was still held when the wait ran out)" in row
    assert str(tmp_path) not in row and ".lock" not in row


def test_a_lock_that_cannot_be_opened_stores_its_errno_name(tmp_path):
    push, _fleet, instances, states = _flow(tmp_path)

    def broken(root):
        try:
            raise OSError(errno.EACCES, NASTY)
        except OSError as exc:
            raise push.instance_state.StateLockError(f"cannot open /home/secret/x.lock: {exc}") from exc

    real = push.instance_state.state_lock
    push.instance_state.state_lock = broken
    try:
        assert _run_main_flow(push, tmp_path, instances, states) == 0
    finally:
        push.instance_state.state_lock = real
    row = instance_state.take_notice()
    assert row is not None and "(the lock could not be taken (EACCES))" in row
    _no_leak(row)


def test_member_names_of_a_refused_capture_are_relative_bounded_and_escaped(tmp_path):
    push, _fleet, instances, states = _flow(tmp_path)
    _with_real_archives(push)
    victim = tmp_path / "victim"
    victim.mkdir()
    (push.CACHE_PATH / ("a" * 200)).symlink_to(victim)
    (push.CACHE_PATH / "line\nforged: password=hunter2").symlink_to(victim)
    for number in range(9):
        (push.CACHE_PATH / f"n{number}").symlink_to(victim)
    assert _run_main_flow(push, tmp_path, instances, states) == 2
    row = instance_state.take_refusal()
    assert row is not None and "\n" not in row and len(row) <= instance_state.REFUSAL_MAX_LENGTH
    assert str(tmp_path) not in row and "victim" not in row, "relative to the capture, never absolute"
    assert "line\\nforged" in row, "escaped"
    shown = row.split(": ", 1)[1].rsplit(". They were not sent", 1)[0].split(", ")
    assert len(shown) <= 5 + 1, "at most five names"
    assert all(len(name) <= 80 for name in shown[:5]), shown
    assert "a" * 100 not in row and "cache/aaa" in row


def test_a_link_in_a_capture_names_its_members_in_the_cause_of_a_kept_copy(tmp_path):
    push, _fleet, instances, states = _flow(tmp_path)
    _plant_in_the_capture(push, tmp_path, lambda capture, victim: (capture / "shared" / "cache" / ("y" * 150)).symlink_to(victim))
    assert _run_main_flow(push, tmp_path, instances, states) == 0
    row = instance_state.take_notice()
    assert row is not None and "the capture held links that leave it or entries that are not regular files: cache/yyy" in row
    assert "y" * 100 not in row and len(row) <= instance_state.REFUSAL_MAX_LENGTH
    _no_leak(row, tmp_path)


def test_the_state_root_refusal_stores_no_path(tmp_path):
    def plant(push):
        foreign = tmp_path / "foreign-state"
        (foreign / "instances").mkdir(parents=True)
        root = push.CONFIRMED_SET_PATH
        root.parent.mkdir(parents=True)
        root.symlink_to(foreign)

    push, code = _startup_over(tmp_path, plant=plant)
    assert code == 2
    row = instance_state.take_refusal()
    assert row == (
        "Not pushing: the recovery state directory of this worker, or the directory of its instances, is a symbolic link. "
        "Nothing was sent; the next dispatch pushes again"
    )
    (logged,) = _errors(push)
    assert str(push.CONFIRMED_SET_PATH) in logged, "the log keeps the path"


@pytest.mark.parametrize("plugin", ["jobs", "misc"])
def test_the_live_cache_link_refusal_stores_no_path(tmp_path, plugin):
    push, code = _startup_over(tmp_path, plant=_link_cache_directory(plugin, tmp_path))
    assert code == 2
    row = instance_state.take_refusal()
    assert row == (
        "Not pushing: a plugin directory of the live cache is a symbolic link, and a retired private key behind it would be captured and pushed to every instance. "
        "Nothing was sent; the next dispatch pushes again"
    )
    assert str(push.CACHE_PATH / plugin) in _errors(push)[0], "the log keeps the path"


def test_the_publication_lock_refusal_stores_a_closed_cause(tmp_path, monkeypatch):
    def plant(push):
        def busy(root, *args, **kwargs):
            raise instance_state.StateLockError(f"{root}.publish is still held after 600s")

        monkeypatch.setattr(instance_state, "publication_lock", busy)

    push, code = _startup_over(tmp_path, plant=plant)
    assert code == 2
    row = instance_state.take_refusal()
    assert row == (
        "Not pushing: another publication (the worker's cache push) still owns the instances (the lock was still held when the wait ran out). "
        "Nothing was sent; the next dispatch pushes again"
    )
    assert str(tmp_path) not in row


# ── every call site, by construction ──────────────────────────────────────────────────────────────────────────────────

NOTING = {"note_refusal", "note_notice", "_refuse"}
SAFE_CALLS = {
    "row_cause",
    "row_kind",
    "keep_failure_cause",
    "_round_failure_line",
    "_host_names",
    "type",
    "reload_refusal_line",
    "recovery_copy_notice",
    "refused_notice",
}
EXCEPTION_NAMES = {"exc", "e", "err", "error", "exception"}


def _call_name(node):
    func = node.func
    return func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")


def _names_outside_safe_calls(node):
    """The names an expression reads, not looking inside a call of a function that turns an exception into row text."""
    if isinstance(node, ast.Call) and _call_name(node) in SAFE_CALLS:
        return set()
    if isinstance(node, ast.Name):
        return {node.id}
    found = set()
    for child in ast.iter_child_nodes(node):
        found |= _names_outside_safe_calls(child)
    return found


def _tainted(function, expression, seen=()):
    names = _names_outside_safe_calls(expression)
    if names & EXCEPTION_NAMES:
        return True
    for name in names - set(seen):
        for statement in ast.walk(function):
            if isinstance(statement, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in statement.targets):
                if _tainted(function, statement.value, (*seen, name)):
                    return True
    return False


def _row_argument(node):
    """What the call stores: the text itself, or for `_refuse(line, row)` the second argument (the first is only logged)."""
    return node.args[1] if _call_name(node) == "_refuse" and len(node.args) > 1 else node.args[0]


def _sites(path):
    tree = ast.parse(path.read_text())
    sites = []
    for function in ast.walk(tree):
        if isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for node in ast.walk(function):
                if isinstance(node, ast.Call) and _call_name(node) in NOTING and node.args:
                    sites.append((function, node))
    # statements at module level (the main flow's handlers)
    for node in tree.body:
        for call in ast.walk(node):
            if isinstance(call, ast.Call) and _call_name(call) in NOTING and call.args and not isinstance(node, ast.FunctionDef):
                sites.append((node, call))
    return sites


@pytest.mark.parametrize("relative", ["src/common/core/jobs/jobs/push-configs.py", "src/worker/tasks.py"])
def test_no_call_that_stores_a_row_text_puts_an_exception_in_it(relative):
    sites = _sites(ROOT / relative)
    assert sites, relative
    print(f"{relative}: {sorted({node.lineno for _function, node in sites})}")
    bad = [f"{relative}:{node.lineno} {ast.unparse(node)}" for function, node in sites if _tainted(function, _row_argument(node))]
    assert not bad, "\n".join(bad)


# ── FIX-ROW-11: two refusals noted in one run, the row keeps the FIRST (the cause comes before its consequences) ─────────────────────────────────────


def test_two_notes_in_one_run_give_the_first():
    instance_state.note_refusal("the cause")
    instance_state.note_refusal("its consequence")
    assert instance_state.take_refusal() == "the cause"
    assert instance_state.take_refusal() is None, "taking empties the slot"


def test_a_note_put_back_after_a_take_is_the_first_of_the_next_round_of_notes():
    """The put-back that follows a failed push takes the line, does its own work and re-notes it: the slot then holds exactly that line."""
    instance_state.note_refusal("the cause")
    kept = instance_state.take_refusal()
    instance_state.note_refusal("a line of the put-back")
    instance_state.take_refusal()
    instance_state.note_refusal(kept)
    assert instance_state.take_refusal() == "the cause"


def test_a_prepare_failure_and_a_capture_with_links_in_one_push_store_the_prepare_line(tmp_path):
    """The `envlink` case of VPS-LIVE-8: the worker log has both lines, and the row used to keep the later, the consequence."""
    push, _fleet, instances, states = _flow(tmp_path)
    _with_real_archives(push)
    victim = tmp_path / "victim"
    victim.mkdir()
    (push.CACHE_PATH / "evil").symlink_to(victim)
    real = push._config_with_api_token

    def config(data, token):
        if token == "token-bw-2":
            raise ValueError(NASTY)
        return real(data, token)

    push._config_with_api_token = config
    assert _run_main_flow(push, tmp_path, instances, states) == 2
    assert _logged(push, "error", "Failed to prepare") and _logged(push, "warning", "holds links"), "both lines are logged"
    row = instance_state.take_refusal()
    assert row == "Failed to prepare instance-specific configuration for bw-2: ValueError"
    _no_leak(row)

"""The pre-push backup survives a swap that raises, and a NGINX worker killed in the middle of it (BW-3297).

Both left the live tree half applied and then lost the only complete copy: the raise path removed it at once, and after a kill
the next push started by removing it. Real `tar`, `cp`, `mv`, `rm` and the shipped `POST /confs` handler under a temporary root.
"""

import os
import shutil
import time

import pytest

from test_pushswap_refused_push_lua import _tree, instance  # noqa: F401

pytestmark = [
    pytest.mark.skipif(shutil.which("lua") is None, reason="the lua interpreter is not installed"),
    pytest.mark.skipif(os.geteuid() == 0, reason="root writes into a read-only directory"),
]

# What a swap does before it can be interrupted: an entry of the live tree is gone, a new one is half there.
HALF = 'os.execute("rm \'" .. destination .. "/a\'; echo half > \'" .. destination .. "/b\'")'
RAISES = f"pushswap.swap = function(destination) {HALF} error('boom') end\n"
KILLED = f"pushswap.swap = function(destination) {HALF} os.exit(137) end\n"
FAILS_CLEAN = 'pushswap.swap = function() return false, "simulated", false end\n'
STUCK = 'pushswap.swap = function() return false, "simulated", true end\n'

OLD = {"a": "old a"}
LOG = 'logger = { log = function(_, _, line) io.stderr:write(line, "\\n") end }\n'


def _killed(push, destination):
    with pytest.raises(AssertionError):
        push({"c": "never"}, inject=KILLED)
    # The staged tree stays inside the destination too; the next push removes it.
    assert {name: text for name, text in _tree(destination).items() if not name.startswith(".bw-")} == {"b": "half\n"}


@pytest.fixture
def pushed(instance):  # noqa: F811
    push, destination, scratch, logs = instance
    assert push({"a": "old a"})[0] == 200
    return push, destination, scratch, logs


def _copies(scratch) -> list:
    return [_tree(path) for path in sorted(scratch.iterdir()) if path.is_dir()]


def test_a_swap_that_raises_puts_the_live_tree_back(pushed):
    push, destination, scratch, _ = pushed
    status, message = push({"c": "new"}, inject=RAISES)

    assert status == 500 and "boom" in message
    assert _tree(destination) == OLD
    assert _copies(scratch) == []


def test_after_a_kill_the_next_successful_push_completes_the_tree_and_removes_the_copy(pushed):
    push, destination, scratch, logs = pushed
    _killed(push, destination)

    assert push({"c": "new"}, inject=LOG)[0] == 200
    assert _tree(destination) == {"c": "new"}
    assert _copies(scratch) == []
    assert "never finished" in logs[-1] and str(scratch / "backup_data.unfinished") in logs[-1]


def test_after_a_kill_a_push_that_fails_keeps_the_copy_of_before_the_interrupted_push(pushed):
    push, destination, scratch, logs = pushed
    _killed(push, destination)

    for _ in range(2):
        assert push({"c": "new"}, inject=LOG + FAILS_CLEAN)[0] == 500
        assert _copies(scratch) == [OLD]
        assert str(scratch / "backup_data.unfinished") in logs[-1]


def test_after_a_kill_a_failed_extract_keeps_the_copy(pushed):
    push, destination, scratch, _ = pushed
    _killed(push, destination)

    assert push({"c": "new"}, broken=True)[0] == 500
    assert _copies(scratch) == [OLD]


def test_after_a_kill_a_push_that_cannot_be_rolled_back_restores_the_tree_of_before(pushed):
    push, destination, scratch, _ = pushed
    _killed(push, destination)
    mode = destination.stat().st_mode

    assert push({"c": "new"}, inject=STUCK)[0] == 500
    assert _tree(destination) == OLD
    assert destination.stat().st_mode == mode  # the copy is private, the restored tree is not made so
    assert _copies(scratch) == []


def test_the_copy_of_an_interrupted_push_is_private(pushed):
    push, destination, scratch, _ = pushed
    _killed(push, destination)

    assert (scratch / "backup_data.unfinished").stat().st_mode & 0o777 == 0o700


def test_the_archive_a_killed_worker_left_is_removed_by_a_later_push(pushed):
    push, _, scratch, _ = pushed
    old, recent = scratch / "api_confs.1.2.tar.gz", scratch / "api_cache.3.4.tar.gz"
    old.write_text("keys")
    recent.write_text("another upload in flight")
    os.utime(old, (time.time() - 7200,) * 2)

    assert push({"c": "new"})[0] == 200
    assert not old.exists() and recent.exists()

"""The worker's job-driven cache round refuses a planted symlink as the recovery state root (or its `instances` directory).

The round reads the states it may keep (`_recovery_targets`), creates its capture, and promotes into the states, all below
`instance_state.STATE_ROOT`. With `accepted -> <an existing recovery set>` it did all three behind the link: the capture and the promotion
rewrote the foreign set, and a sweep of the same directory deleted from it. A rejected or failed round has to keep the last working policy
(QAR Q3), so the round now stops before it touches the directory, sends nothing and leaves the push owed. See
`tests/unit/push_configs/test_state_root_symlink.py` for the full push and every entry point of `instance_state`.
"""

import hashlib
import os
from pathlib import Path

import pytest
from test_delivery_guarantees import LOGGER
from test_job_cache_recovery import Push, _instance, _state, _write


def listing(root: Path) -> dict:
    entries = {}
    for directory, names, files in os.walk(root, followlinks=False):
        for name in (*names, *files):
            path = Path(directory, name)
            relative = path.relative_to(root).as_posix()
            status = path.lstat()
            if path.is_symlink():
                entries[relative] = ("link", os.readlink(path))
            elif path.is_dir():
                entries[relative] = ("dir", status.st_mode)
            else:
                entries[relative] = ("file", status.st_size, status.st_mode, hashlib.sha256(path.read_bytes()).hexdigest())
    return entries


def _victim(tmp_path, instance) -> Path:
    victim = tmp_path.resolve() / "victim-state"
    _state(victim, instance, cache="precious")
    _write(victim / ".capture-dead" / "shared" / "cache", "job.txt", "a capture whose writer is gone")
    _write(victim / "instances" / "ghost", "MANIFEST.json", "{}")
    (victim / "stray.txt").write_text("a stray file")
    return victim


@pytest.fixture(params=["native", "image"])
def parent(request, tmp_path):
    base = tmp_path.resolve()
    if request.param == "image":
        (base / "data" / "lib").mkdir(parents=True)
        directory = base / "var" / "lib" / "bunkerweb"
        directory.parent.mkdir(parents=True)
        directory.symlink_to(base / "data" / "lib")
    else:
        directory = base / "var" / "lib" / "bunkerweb"
        directory.mkdir(parents=True)
    return directory


def _round_over(tmp_path, monkeypatch, instance, installed):
    job = Push(tmp_path, monkeypatch, [instance])
    from test_delivery_guarantees import TASKS

    monkeypatch.setattr(TASKS, "STATE_ROOT", installed)
    job.root = installed
    LOGGER.reset_mock()
    return job


@pytest.mark.parametrize("what", ["root", "instances"])
def test_the_round_leaves_the_set_behind_a_linked_state_root_untouched_and_sends_nothing(tmp_path, monkeypatch, parent, what):
    instance = _instance("bw-1")
    victim = _victim(tmp_path, instance)
    installed = parent / "accepted"
    if what == "root":
        installed.symlink_to(victim)
        planted = installed
    else:
        installed.mkdir(mode=0o700)
        (installed / "instances").symlink_to(victim / "instances")
        planted = installed / "instances"
    before = listing(victim)
    job = _round_over(tmp_path, monkeypatch, instance, installed)
    job.run()
    assert listing(victim) == before, "nothing behind the link was created in, read for deletion, rewritten or removed"
    assert "send" not in job.events and job.sent_from == [], "the round does not go ahead on a state directory it cannot use"
    errors = [str(call.args[0]) for call in LOGGER.error.call_args_list]
    named = [line for line in errors if str(planted) in line and "symlink" in line]
    assert len(named) == 1, errors
    assert "precious" not in named[0] and "bw-1" not in named[0], "no content of the state in the line"


def test_the_round_on_real_directories_still_keeps_its_state_in_both_layouts(tmp_path, monkeypatch, parent):
    instance = _instance("bw-1")
    installed = parent / "accepted"
    _state(installed, instance, cache="old")
    job = _round_over(tmp_path, monkeypatch, instance, installed)
    job.run()
    assert job.cache_of(instance) == {"job.txt": "new"}, "the cache that was sent is promoted into the state"
    assert job.leftovers() == []
    assert not [call for call in LOGGER.error.call_args_list if "symlink" in str(call)]

"""A refused configuration push leaves nothing behind that blocks or loses a recovery (BW-3291).

`rename(2)` refuses to move a directory without write permission to another parent. The copy fallback of `move_entry` then
copied it and could not remove the original: the copy stayed at the destination, every later push answered `cannot park`, and
`rm -rf` had already emptied the writable sub-directories of the original. Separately, when the last-resort restore failed,
the handler removed the pre-swap backup, the only complete copy left. Real `tar`, `cp`, `rm`, `pushswap.lua` and handler.
"""

import os
import shutil
import subprocess
import tarfile
from pathlib import Path

import pytest

from test_pushswap_confs_recovery_lua import _confs_handler, _primitives
from test_pushswap_readonly_dirs_lua import HARNESS, PUSHSWAP

pytestmark = [
    pytest.mark.skipif(shutil.which("lua") is None, reason="the lua interpreter is not installed"),
    pytest.mark.skipif(os.geteuid() == 0, reason="root writes into a read-only directory"),
]

# The swap fails and its ordered undo does too: the handler goes on to clear and restore. Logs go to stderr.
STUCK = """
logger = { log = function(_, _, line) io.stderr:write(line, "\\n") end }
pushswap.swap = function() return false, "simulated", true end
"""


def _write(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)


def _tree(root: Path) -> dict:
    return {str(path.relative_to(root)): path.read_text() if path.is_file() else None for path in sorted(root.rglob("*"))}


@pytest.fixture
def instance(tmp_path):
    """The handler with `/data` and `/var/tmp/bunkerweb` moved under `tmp_path`; `push` archives the tree it is given."""
    destination, scratch = tmp_path / "data", tmp_path / "scratch"
    destination.mkdir()
    scratch.mkdir()
    handler = _confs_handler().replace('destination = "/data"', f'destination = "{destination}"').replace("/var/tmp/bunkerweb/", f"{scratch}/")

    logs = []

    def push(files: dict, *, readonly: tuple = (), stuck: bool = False, inject: str = "", broken: bool = False):
        source = tmp_path / "source"
        source.mkdir()
        for name, content in files.items():
            _write(source / name, content)
        for name in readonly:
            (source / name).mkdir(parents=True, exist_ok=True)
            (source / name).chmod(0o550)
        archive = tmp_path / "archive.tar.gz"
        with tarfile.open(archive, "w:gz") as tar:
            tar.add(source, arcname=".")
        for name in readonly:
            (source / name).chmod(0o750)
        shutil.rmtree(source)
        if broken:
            archive.write_bytes(b"not an archive")
        script = HARNESS % {
            "pushswap": str(PUSHSWAP),
            "swap_fails": "false",
            "archive": str(archive),
            "primitives": _primitives() + "\n" + (STUCK if stuck else "") + inject,
            "handler": handler,
        }
        result = subprocess.run(["lua", "-e", script], capture_output=True, text=True, timeout=60)
        assert result.returncode == 0, result.stderr
        logs.append(result.stderr)
        status, message = result.stdout.strip().split("|", 1)
        return int(status), message

    yield push, destination, scratch, logs
    for path in tmp_path.rglob("*"):  # so pytest can remove the tree
        if path.is_dir() and not path.is_symlink():
            path.chmod(0o750)


def test_a_refused_new_read_only_folder_leaves_the_destination_as_it_was(instance):
    push, destination, scratch, _ = instance
    assert push({"kept/file": "live"})[0] == 200
    before = _tree(destination)

    status, message = push({"kept/file": "next", "top/file": "new"}, readonly=("top",))

    assert status == 500 and "cannot place top" in message and "Permission denied" in message, message
    assert _tree(destination) == before
    assert list(scratch.iterdir()) == []

    status, message = push({"kept/file": "next", "top/file": "new"})
    assert status == 200, message
    assert _tree(destination) == {"kept": None, "kept/file": "next", "top": None, "top/file": "new"}


def test_a_refused_park_does_not_empty_the_writable_folders_of_the_live_tree(instance):
    push, destination, _, _ = instance
    _write(destination / "top" / "sub" / "file", "live")
    (destination / "top").chmod(0o550)

    status, message = push({"top/sub/file": "new"})

    assert status == 500 and "cannot park top" in message, message
    assert (destination / "top" / "sub" / "file").read_text() == "live"


def test_an_empty_read_only_folder_is_still_published_and_replaced(instance):
    """`rm -rf` removes an empty read-only directory, so the copy fallback stays good for it."""
    push, destination, _, _ = instance
    for _ in range(2):
        status, message = push({}, readonly=("top",))
        assert status == 200, message
    assert (destination / "top").stat().st_mode & 0o777 == 0o550


def test_a_copy_that_fails_half_way_is_removed(tmp_path):
    destination, staging = tmp_path / "dest", tmp_path / "staging"
    destination.mkdir()
    _write(staging / "top" / "good", "x")
    _write(staging / "top" / "secret", "y")
    (staging / "top" / "secret").chmod(0o000)
    script = f"""
local rename = os.rename
os.rename = function(from, to)
    if to == "{destination}/top" then return nil, "Invalid cross-device link" end
    return rename(from, to)
end
local ok, message = dofile("{PUSHSWAP}").swap("{destination}", "{staging}")
print(tostring(ok) .. "|" .. tostring(message))
"""
    result = subprocess.run(["lua", "-e", script], capture_output=True, text=True, timeout=60)

    assert result.stdout.startswith("false|cannot place top"), result.stdout + result.stderr
    assert list(destination.iterdir()) == []


def _break_the_restore(destination: Path) -> None:
    """`clear()` cannot empty this directory, so the restore from the backup fails."""
    _write(destination / "locked" / "file", "stuck")
    (destination / "locked").chmod(0o550)


def test_a_failed_restore_keeps_the_pre_swap_backup_and_names_it(instance):
    push, destination, scratch, _ = instance
    _write(destination / "conf" / "file", "first state")
    _break_the_restore(destination)

    status, message = push({"conf/file": "new"}, stuck=True)

    kept = scratch / "backup_data.first"
    assert status == 500 and "the restore failed too" in message, message
    assert str(kept) in message, message
    assert (kept / "conf" / "file").read_text() == "first state"
    assert kept.stat().st_mode & 0o777 == 0o700, "a copy of the whole destination, keys included, now stays on disk"
    assert list(scratch.iterdir()) == [kept]

    (destination / "locked").chmod(0o750)
    status, message = push({"conf/file": "repaired"})
    assert status == 200, message
    assert (kept / "conf" / "file").read_text() == "first state", "a later push removed the kept backup"


def test_kept_backups_are_bounded_to_the_first_and_the_latest(instance):
    push, destination, scratch, logs = instance
    _write(destination / "conf" / "file", "first state")
    _break_the_restore(destination)

    for state in ("second state", "third state", "fourth state"):
        assert push({"conf/file": "new"}, stuck=True)[0] == 500
        _write(destination / "conf" / "file", state)

    assert sorted(entry.name for entry in scratch.iterdir()) == ["backup_data.first", "backup_data.last"]
    assert (scratch / "backup_data.first" / "conf" / "file").read_text() == "first state"
    assert (scratch / "backup_data.last" / "conf" / "file").read_text() == "third state"
    assert f"replacing the kept pre-swap backup {scratch}/backup_data.last" in logs[-1]

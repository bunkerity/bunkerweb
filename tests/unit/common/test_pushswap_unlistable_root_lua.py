"""A directory that cannot be listed is never an empty directory.

``pushswap.swap`` used to list both roots through ``ls -A1 ... 2>/dev/null``, which answers an empty list
for a directory it cannot read, a missing one, or a pipe that dies. With the staging root unlistable, no
entry was incoming, so the stale-entry sweep parked EVERY live entry of the destination in the trash and
``swap`` returned success: the instance lost its working configuration and the caller was told all was well.

Both roots now go through ``list_checked``; a failed listing aborts ``swap`` before anything is moved,
created or removed. ``clear`` and ``reap_rescues`` use the same listing.
"""

import os
import shutil
import stat
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
PUSHSWAP_LUA = ROOT / "src" / "bw" / "lua" / "bunkerweb" / "pushswap.lua"

pytestmark = pytest.mark.skipif(shutil.which("lua") is None, reason="the lua binary is not installed")

needs_non_root = pytest.mark.skipif(os.geteuid() == 0, reason="root reads any directory, a mode cannot make one unlistable")

SCRIPT = """
package.path = "{lua_dir}/?.lua;" .. package.path
local pushswap = require("bunkerweb.pushswap")
local root = "{root}"
{body}
"""


def _lua(tmp_path: Path, body: str) -> str:
    assert PUSHSWAP_LUA.is_file(), f"{PUSHSWAP_LUA} is gone"
    result = subprocess.run(
        ["lua", "-e", SCRIPT.format(lua_dir=(ROOT / "src" / "bw" / "lua").as_posix(), root=tmp_path.as_posix(), body=body)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    return result.stdout


def _live_destination(tmp_path: Path) -> Path:
    dest = tmp_path / "dest"
    (dest / "server-http").mkdir(parents=True)
    (dest / "server-http" / "a.conf").write_text("live a", encoding="utf-8")
    (dest / "http").mkdir()
    (dest / "http" / "b.conf").write_text("live b", encoding="utf-8")
    (dest / "top.conf").write_text("live top", encoding="utf-8")
    return dest


def _snapshot(path: Path) -> dict:
    tree = {}
    for item in sorted(path.rglob("*")):
        relative = item.relative_to(path).as_posix()
        tree[relative] = "<dir>" if item.is_dir() else item.read_text(encoding="utf-8")
    return tree


def _swap(tmp_path: Path, staging: str) -> str:
    body = f'local ok, err, incomplete = pushswap.swap(root .. "/dest", {staging})\n'
    body += 'print("swap:", tostring(ok), tostring(err), tostring(incomplete))'
    return _lua(tmp_path, body)


def test_a_missing_staging_root_refuses_the_swap_and_leaves_the_destination_alone(tmp_path):
    dest = _live_destination(tmp_path)
    before = _snapshot(dest)

    out = _swap(tmp_path, 'root .. "/dest/.bw-staging"')

    assert "swap:\tfalse" in out, out
    assert "staging" in out, f"the refusal must name the root it could not list: {out}"
    assert out.strip().endswith("false"), f"nothing was moved, so the rollback is not incomplete: {out}"
    assert _snapshot(dest) == before, "a refused swap must leave the destination tree exactly as it was"


@needs_non_root
def test_an_unreadable_staging_root_refuses_the_swap_and_leaves_the_destination_alone(tmp_path):
    dest = _live_destination(tmp_path)
    staging = dest / ".bw-staging"
    staging.mkdir()
    (staging / "new.conf").write_text("new", encoding="utf-8")
    before = _snapshot(dest)
    staging.chmod(0)
    try:
        out = _swap(tmp_path, 'root .. "/dest/.bw-staging"')
    finally:
        staging.chmod(stat.S_IRWXU)

    assert "swap:\tfalse" in out, out
    assert _snapshot(dest) == before, "a refused swap must leave the destination tree exactly as it was"


@needs_non_root
def test_an_unreadable_destination_refuses_the_swap_before_any_entry_is_touched(tmp_path):
    dest = _live_destination(tmp_path)
    staging = tmp_path / "elsewhere"
    staging.mkdir()
    (staging / "new.conf").write_text("new", encoding="utf-8")
    before = _snapshot(dest)
    dest.chmod(stat.S_IXUSR | stat.S_IWUSR)
    try:
        out = _swap(tmp_path, 'root .. "/elsewhere"')
    finally:
        dest.chmod(stat.S_IRWXU)

    assert "swap:\tfalse" in out, out
    assert "destination" in out, f"the refusal must name the root it could not list: {out}"
    assert _snapshot(dest) == before
    assert not (dest / ".bw-trash").exists(), "the trash must not be opened for a swap that cannot start"
    assert (staging / "new.conf").exists(), "the staged copy must not be moved either"


def test_a_listable_empty_staging_root_still_sweeps_as_before(tmp_path):
    """The check must not turn a real, empty staging root into a refusal: an empty push still clears the tree."""
    dest = _live_destination(tmp_path)
    (dest / ".bw-staging").mkdir()

    out = _swap(tmp_path, 'root .. "/dest/.bw-staging"')

    assert "swap:\ttrue" in out, out
    assert [name for name in os.listdir(dest) if not name.startswith(".bw-")] == []


@needs_non_root
def test_clear_does_not_report_success_for_a_directory_it_cannot_list(tmp_path):
    dest = _live_destination(tmp_path)
    before = _snapshot(dest)
    dest.chmod(stat.S_IXUSR | stat.S_IWUSR)
    try:
        out = _lua(tmp_path, 'local ok, err = pushswap.clear(root .. "/dest")\nprint("clear:", tostring(ok), tostring(err))')
    finally:
        dest.chmod(stat.S_IRWXU)

    assert "clear:\tfalse" in out, out
    assert _snapshot(dest) == before


def test_clear_still_removes_the_unreserved_entries_of_a_listable_directory(tmp_path):
    dest = _live_destination(tmp_path)
    (dest / ".bw-trash").mkdir()

    out = _lua(tmp_path, 'print("clear:", tostring(pushswap.clear(root .. "/dest")))')

    assert "clear:\ttrue" in out, out
    assert sorted(os.listdir(dest)) == [".bw-trash"]


@needs_non_root
def test_reap_rescues_removes_nothing_from_a_directory_it_cannot_list(tmp_path):
    dest = tmp_path / "dest"
    (dest / ".bw-rescue.100").mkdir(parents=True)
    dest.chmod(stat.S_IXUSR | stat.S_IWUSR)
    try:
        out = _lua(tmp_path, 'print("reaped:", pushswap.reap_rescues(root .. "/dest", 9999999999))')
    finally:
        dest.chmod(stat.S_IRWXU)

    assert "reaped:\t0" in out, out
    assert (dest / ".bw-rescue.100").is_dir()

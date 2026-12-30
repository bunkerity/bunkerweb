"""Every `rm` a push runs is one `free_dead_swap_lock` can see, so the lock of a killed worker stays while it removes (`api.lua`).

A shell replaces itself with its last command, so the path has to be in the argv of `rm` itself: a stub `rm` records it.
"""

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
LUA_DIR = ROOT / "src" / "bw" / "lua" / "bunkerweb"
PUSHSWAP = LUA_DIR / "pushswap.lua"

pytestmark = pytest.mark.skipif(shutil.which("lua") is None, reason="the lua interpreter is not installed")

# Every rename of or onto the live entry `top` fails, as on overlayfs: the copy fallback of move_entry runs.
COPY_FALLBACK = """
local rename = os.rename
os.rename = function(from, to)
    if from == "{entry}" or to == "{entry}" then return nil, "Invalid cross-device link" end
    return rename(from, to)
end
"""


def _removals(tmp_path: Path, lua: str, cp_fails_onto: str = "", before_load: str = "") -> list:
    """The argument lines of every `rm` the script spawned."""
    bin_dir, log = tmp_path / "bin", tmp_path / "rm.log"
    bin_dir.mkdir()
    stubs = {"rm": f'echo "$*" >> "{log}"\nexec {shutil.which("rm")} "$@"'}
    if cp_fails_onto:
        stubs["cp"] = f'[ "$3" = "{cp_fails_onto}" ] && exit 1\nexec {shutil.which("cp")} "$@"'
    for name, body in stubs.items():
        (bin_dir / name).write_text(f"#!/bin/sh\n{body}\n")
        (bin_dir / name).chmod(0o755)
    script = f'{before_load}\nlocal pushswap = dofile("{PUSHSWAP}")\n{lua}'
    result = subprocess.run(["lua", "-e", script], capture_output=True, text=True, timeout=60, env=os.environ | {"PATH": f"{bin_dir}:{os.environ['PATH']}"})
    assert result.returncode == 0, result.stdout + result.stderr
    return log.read_text().splitlines()


def _seen_pattern() -> str:
    return re.search(r"p='([^']+)'; ", (LUA_DIR / "api.lua").read_text(encoding="utf-8")).group(1)


def _tree(root: Path) -> None:
    (root / "top").mkdir(parents=True)
    (root / "top" / "file").write_text(root.name)


def _assert_seen(removals: list, entry: Path) -> None:
    assert any(str(entry) in line.split() for line in removals), removals
    assert [line for line in removals if not re.search(_seen_pattern(), line)] == []


def test_the_clear_before_a_restore_is_seen(tmp_path):
    destination = tmp_path / "dest"
    _tree(destination)

    removals = _removals(tmp_path, f'assert(pushswap.clear("{destination}"))')

    _assert_seen(removals, destination / "top")
    assert list(destination.iterdir()) == []


def test_parking_an_entry_that_has_to_be_copied_is_seen(tmp_path):
    destination, staging = tmp_path / "dest", tmp_path / "staging"
    _tree(destination)
    _tree(staging)
    entry = destination / "top"

    removals = _removals(tmp_path, f'assert(pushswap.swap("{destination}", "{staging}"))', before_load=COPY_FALLBACK.format(entry=entry))

    _assert_seen(removals, entry)
    assert (entry / "file").read_text() == "staging"


def test_removing_a_copy_that_failed_is_seen(tmp_path):
    destination, staging = tmp_path / "dest", tmp_path / "staging"
    _tree(destination)
    _tree(staging)
    entry = destination / "top"
    swap = f'assert(not pushswap.swap("{destination}", "{staging}"))'

    removals = _removals(tmp_path, swap, cp_fails_onto=str(entry), before_load=COPY_FALLBACK.format(entry=entry))

    _assert_seen(removals, entry)

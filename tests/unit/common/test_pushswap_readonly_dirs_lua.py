"""A pushed directory without write permission must not be left behind, nor block the pushes that follow (BW-2923).

`rm -rf` cannot empty a directory its owner may not write to. `POST /confs` keeps the modes of the archive (a 0550 directory
stays 0550), so a failed push left `.bw-staging` behind, and the pre-swap backup or the parked originals of a good push stayed
too: the next push opens by removing them, fails, and every later one with it. Real `tar`, `cp`, `rm` and the shipped
`pushswap.lua` and handler, under a temporary root.
"""

import os
import shutil
import subprocess
import tarfile
from pathlib import Path

import pytest

from test_pushswap_confs_recovery_lua import _confs_handler, _primitives

ROOT = Path(__file__).resolve().parents[3]
PUSHSWAP = ROOT / "src" / "bw" / "lua" / "bunkerweb" / "pushswap.lua"

pytestmark = [
    pytest.mark.skipif(shutil.which("lua") is None, reason="the lua interpreter is not installed"),
    pytest.mark.skipif(os.geteuid() == 0, reason="root writes into a read-only directory"),
]

HARNESS = """
ngx = { now = function() return 1000 end, sleep = function() end, worker = { pid = function() return 4242 end }, var = { connection = 7 }, req = { get_uri_args = function() return {} end } }
local key_value = nil
shared = { internalstore = { safe_add = function(_, _, value) key_value = value return true end } }
internalstore = { get = function() return key_value end, delete = function() key_value = nil end }
logger = { log = function() end }
ERR, NOTICE, HTTP_OK, HTTP_INTERNAL_SERVER_ERROR, HTTP_BAD_REQUEST, HTTP_SERVICE_UNAVAILABLE = 1, 5, 200, 500, 400, 503
SWAP_LOCK_KEY, SWAP_LOCK_TTL, PUSH_LOCK_WAIT, NEEDS_CONFIG_PATH = "key", 900, 10, "/nonexistent"
-- LuaJIT's os.execute answers the exit status, which is what the handler compares with 0; a newer Lua answers true.
execute = function(cmd)
    local ok, _, code = os.execute(cmd)
    if type(ok) == "number" then return ok end
    return ok and 0 or code
end
open, remove = io.open, os.remove
pushswap = dofile([[%(pushswap)s]])
if %(swap_fails)s then pushswap.swap = function() return false, "simulated", false end end

local function upload_of(path)
    local file = assert(io.open(path, "rb"))
    local chunks = { { "body", file:read("*a") }, { "eof" } }
    file:close()
    return { new = function() return { set_timeout = function() end, read = function()
        local chunk = table.remove(chunks, 1)
        return chunk[1], chunk[2]
    end } end }
end
upload = upload_of([[%(archive)s]])

%(primitives)s

api = { global = { POST = {} } }
%(handler)s
local out = api.global.POST["^/confs$"]({ ctx = { bw = { uri = "/data" } }, response = function(_, status, _, message) return { status, message } end })
print(string.format("%%d|%%s", out[1], out[2]))
"""


@pytest.fixture
def instance(tmp_path):
    """The handler with `/data` and `/var/tmp/bunkerweb` moved under `tmp_path`, and an archive holding a read-only directory."""
    destination, scratch, source = tmp_path / "data", tmp_path / "scratch", tmp_path / "source"
    for directory in (destination, scratch, source / "plug" / "sealed"):
        directory.mkdir(parents=True)
    (source / "plug" / "sealed" / "file").write_text("content")
    (source / "plug" / "sealed").chmod(0o550)
    archive = tmp_path / "archive.tar.gz"
    with tarfile.open(archive, "w:gz") as tar:
        tar.add(source, arcname=".")

    handler = _confs_handler().replace('destination = "/data"', f'destination = "{destination}"').replace("/var/tmp/bunkerweb/", f"{scratch}/")

    def push(*, swap_fails=False):
        script = HARNESS % {
            "pushswap": str(PUSHSWAP),
            "swap_fails": str(swap_fails).lower(),
            "archive": str(archive),
            "primitives": _primitives(),
            "handler": handler,
        }
        result = subprocess.run(["lua", "-e", script], capture_output=True, text=True, timeout=60)
        assert result.returncode == 0, result.stderr
        status, message = result.stdout.strip().split("|", 1)
        return int(status), message

    yield push, destination, scratch
    for path in tmp_path.rglob("*"):  # so pytest can remove the tree
        if path.is_dir() and not path.is_symlink():
            path.chmod(0o750)


def test_a_failed_push_leaves_neither_staging_nor_backup(instance):
    push, destination, scratch = instance
    assert push()[0] == 200

    assert push(swap_fails=True) == (500, "cannot swap configuration : simulated")

    assert not (destination / ".bw-staging").exists()
    assert list(scratch.iterdir()) == []
    assert (destination / "plug" / "sealed" / "file").read_text() == "content"


def test_good_pushes_keep_succeeding_and_leave_nothing_behind(instance):
    push, destination, scratch = instance
    for _ in range(3):
        status, message = push()
        assert status == 200, message
        assert sorted(entry.name for entry in destination.iterdir()) == ["plug"]
        assert list(scratch.iterdir()) == []
    assert (destination / "plug" / "sealed").stat().st_mode & 0o777 == 0o550, "the published tree keeps the mode it was pushed with"


def test_what_an_earlier_push_left_behind_does_not_block_the_next_one(instance):
    """A worker killed mid-push, or an instance upgraded with such a leftover already there."""
    push, destination, scratch = instance
    for leftover in (destination / ".bw-staging" / "sealed", scratch / "backup_data" / "sealed", destination / ".bw-trash" / "plug" / "sealed"):
        leftover.mkdir(parents=True)
        (leftover / "file").write_text("old")
        leftover.chmod(0o550)

    status, message = push()

    assert status == 200, message
    assert sorted(entry.name for entry in destination.iterdir()) == ["plug"]
    assert list(scratch.iterdir()) == []

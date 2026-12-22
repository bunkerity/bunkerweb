"""An abandoned plugin upload does not stay in ``TMP_DIR/ui/.bw-uploads`` forever.

Only the scratch copy of a claimed upload was ever removed: the per-administrator folder of an upload that
nobody refreshed stayed until the temporary directory was cleaned. The next upload sweeps the stale ones.
"""

import os
import time
from hashlib import sha256

import test_plugins_pending_uploads as pending
from test_plugins_pending_uploads import _upload, _zip

DAY = 24 * 3600

# Fixtures of the sibling module, re-exported by name so pytest registers them here.
route_module = pending.route_module
env = pending.env


def _owner_folder(env, name, age):
    folder = env.tmp / "ui" / ".bw-uploads" / sha256(name.encode()).hexdigest()
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "plugin.zip").write_bytes(b"pending")
    stamp = time.time() - age
    for path in (folder / "plugin.zip", folder):
        os.utime(path, (stamp, stamp))
    return folder


def _archive():
    return _zip({"plugin.json": '{"id": "myplugin", "name": "Plug", "description": "d", "version": "1.0", "stream": "no", "settings": {}}'})


def test_a_stale_owner_folder_is_swept_by_the_next_upload(env):
    stale = _owner_folder(env, "gone", 3 * DAY)

    _upload(env, "plugin.zip", _archive())

    assert not stale.exists()


def test_a_recent_owner_folder_is_kept(env):
    recent = _owner_folder(env, "busy", 60)

    _upload(env, "plugin.zip", _archive())

    assert (recent / "plugin.zip").read_bytes() == b"pending"


def test_the_uploaders_own_folder_is_kept_whatever_its_age(env):
    own = env.module.TMP_DIR / "ui" / ".bw-uploads"
    _upload(env, "plugin.zip", _archive())
    (folder,) = [path for path in own.iterdir()]
    old = time.time() - 3 * DAY
    os.utime(folder / "plugin.zip", (old, old))
    os.utime(folder, (old, old))

    _upload(env, "second.zip", _archive())

    assert (folder / "plugin.zip").is_file() and (folder / "second.zip").is_file()


def test_a_symlink_in_the_root_is_never_followed(env):
    outside = env.tmp / "outside"
    outside.mkdir()
    (outside / "keep.txt").write_text("keep")
    root = env.tmp / "ui" / ".bw-uploads"
    root.mkdir(parents=True)
    link = root / sha256(b"link").hexdigest()
    link.symlink_to(outside, target_is_directory=True)
    old = time.time() - 3 * DAY
    os.utime(outside, (old, old))
    os.utime(link, (old, old), follow_symlinks=False)

    _upload(env, "plugin.zip", _archive())

    assert (outside / "keep.txt").read_text() == "keep"


def test_a_name_that_is_not_an_owner_digest_is_left_alone(env):
    other = env.tmp / "ui" / ".bw-uploads" / "not-an-owner"
    other.mkdir(parents=True)
    old = time.time() - 3 * DAY
    os.utime(other, (old, old))

    _upload(env, "plugin.zip", _archive())

    assert other.is_dir()

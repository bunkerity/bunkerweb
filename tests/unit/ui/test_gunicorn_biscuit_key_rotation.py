"""The UI's gunicorn startup hook follows the same Biscuit key precedence as the API's.

In the all-in-one image the API and the UI read the same ``BISCUIT_PUBLIC_KEY`` / ``BISCUIT_PRIVATE_KEY`` variables. The
API lets a complete pair replace the stored key files (the way to rotate after a compromise) and refuses to start on a
half or mismatched pair. The UI used to read the files first and the environment only when no valid file pair existed, so
after a rotation the two services disagreed about the keys. The real hook runs here against real ``biscuit_auth`` keys;
only the container paths are moved into ``tmp_path`` and the database and plugin reload are replaced.
"""

import os
import runpy
import stat
import sys
import threading
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock

import pytest
from biscuit_auth import Biscuit, BiscuitBuilder, KeyPair, PrivateKey, PublicKey

CONF = Path(__file__).resolve().parents[3] / "src/ui/utils/gunicorn.conf.py"


def _pair():
    """A fresh key pair as the two strings the UI stores."""
    pair = KeyPair()
    return repr(pair.public_key), repr(pair.private_key)


class _Hook:
    def __init__(self, hook, tmp_path, monkeypatch, caplog):
        self.hook = hook
        self.scope = hook.__globals__
        self.tmp_path = tmp_path
        self.monkeypatch = monkeypatch
        self.caplog = caplog
        self.public = tmp_path / "biscuit.pub"
        self.private = tmp_path / "biscuit.key"

    def start(self):
        self.hook(None)

    def keys(self):
        return self.public.read_text(encoding="utf-8"), self.private.read_text(encoding="utf-8")

    def critical(self):
        """What the operator is told: the hook writes the reason to the error file the health check reads."""
        error_file = self.scope["ERROR_FILE"]
        return error_file.read_text(encoding="utf-8") if error_file.is_file() else ""

    def set_env(self, public=None, private=None):
        for name, value in (("BISCUIT_PUBLIC_KEY", public), ("BISCUIT_PRIVATE_KEY", private)):
            if value is None:
                self.monkeypatch.delenv(name, raising=False)
            else:
                self.monkeypatch.setenv(name, value)


class _Database:
    """The test database seen through the hook: already initialized, and kept open when the hook closes its handle."""

    def __init__(self, ui_db):
        self._db = ui_db

    def close(self):
        pass

    def get_metadata(self):
        return {"is_initialized": True}

    def __getattr__(self, attr):
        return getattr(self._db, attr)


@pytest.fixture
def hook(ui_db, tmp_path, monkeypatch, caplog):
    monkeypatch.setattr(sys, "path", sys.path.copy())
    deps = ModuleType("app.dependencies")  # the real one would build a database at import time
    deps.reload_plugins = Mock()
    monkeypatch.setitem(sys.modules, "app.dependencies", deps)
    for name in (
        "CUSTOM_LOG_LEVEL",
        "LOG_LEVEL",
        "CAPTURE_OUTPUT",
        "LOG_FILE_PATH",
        "DEBUG",
        "ADMIN_USERNAME",
        "ADMIN_PASSWORD",
        "OVERRIDE_ADMIN_CREDS",
        "TOTP_ENCRYPTION_KEYS",
        "TOTP_SECRETS",
        "BISCUIT_PUBLIC_KEY",
        "BISCUIT_PRIVATE_KEY",
    ):
        monkeypatch.delenv(name, raising=False)

    namespace = runpy.run_path(str(CONF))
    on_starting = namespace["on_starting"]
    paths = {name: tmp_path / name for name in ("TMP_DIR", "TMP_UI_DIR", "RUN_DIR", "LIB_DIR", "UI_WORKER_TMP_DIR")}
    paths.update(
        ERROR_FILE=paths["TMP_DIR"] / "ui.error",
        UI_DATA_FILE=paths["TMP_DIR"] / "ui_data.json",
        UI_SESSIONS_CACHE=paths["LIB_DIR"] / "sessions",
        TMP_PID_FILE=paths["RUN_DIR"] / "tmp-ui.pid",
        FLASK_SECRET_FILE=paths["LIB_DIR"] / ".flask_secret",
        FLASK_SECRET_HASH_FILE=paths["LIB_DIR"] / ".flask_secret.hash",
        TOTP_ENCRYPTION_KEYS_FILE=paths["LIB_DIR"] / ".totp_keys.json",
        TOTP_ENCRYPTION_HASH_FILE=paths["LIB_DIR"] / ".totp_keys.hash",
        TOTP_SECRETS_FILE=paths["LIB_DIR"] / ".totp_secrets.json",
        TOTP_HASH_FILE=paths["LIB_DIR"] / ".totp_secrets.hash",
        BISCUIT_PUBLIC_KEY_FILE=tmp_path / "biscuit.pub",
        BISCUIT_PRIVATE_KEY_FILE=tmp_path / "biscuit.key",
        BISCUIT_PUBLIC_KEY_HASH_FILE=tmp_path / "biscuit.pub.hash",
        BISCUIT_PRIVATE_KEY_HASH_FILE=tmp_path / "biscuit.key.hash",
    )
    on_starting.__globals__.update(  # run_path returns a copy; the hook keeps the original globals mapping
        paths,
        UIDatabase=lambda *_args, **_kwargs: _Database(ui_db),
        worker_tmp_dir="/missing-shm",
        handle_docker_secrets=lambda: {},
        get_latest_stable_release=lambda: "unknown",
    )
    caplog.set_level("INFO")
    return _Hook(on_starting, tmp_path, monkeypatch, caplog)


def test_keys_are_generated_once_and_reused_across_restarts(hook):
    hook.start()
    first = hook.keys()
    assert first[0] and first[1]
    assert stat.S_IMODE(hook.public.stat().st_mode) == 0o600
    assert stat.S_IMODE(hook.private.stat().st_mode) == 0o600

    hook.start()
    hook.start()

    assert hook.keys() == first, "no key supplied: the generated files keep being used (an upgrade keeps its tokens)"


def test_environment_keys_replace_existing_key_files(hook):
    hook.start()
    old = hook.keys()
    new_public, new_private = _pair()
    hook.set_env(new_public, new_private)

    hook.start()

    assert hook.keys() == (new_public, new_private)
    assert (new_public, new_private) != old
    assert (hook.tmp_path / "biscuit.pub.hash").read_text() != "" and (hook.tmp_path / "biscuit.key.hash").read_text() != ""
    assert stat.S_IMODE(hook.public.stat().st_mode) == 0o600
    assert stat.S_IMODE(hook.private.stat().st_mode) == 0o600
    assert not list(hook.tmp_path.glob(".*.tmp")), "no temporary file is left behind"

    hook.start()
    assert hook.keys() == (new_public, new_private), "a second start with the same keys changes nothing"


def test_a_token_of_the_replaced_key_stops_verifying(hook):
    hook.start()
    old_public, old_private = hook.keys()
    token = BiscuitBuilder('user("ci");').build(PrivateKey(old_private)).to_base64()
    Biscuit.from_base64(token, PublicKey(old_public))  # control: the old key verifies it

    hook.set_env(*_pair())
    hook.start()

    with pytest.raises(Exception):
        Biscuit.from_base64(token, PublicKey(hook.public.read_text().strip()))


def test_environment_keys_on_a_fresh_volume_are_stored(hook):
    public, private = _pair()
    hook.set_env(public, private)

    hook.start()

    assert hook.keys() == (public, private)


def test_environment_keys_win_over_files_edited_by_hand(hook):
    public, private = _pair()
    hook.set_env(public, private)
    hook.start()
    hook.public.write_text(_pair()[0])  # the hash files still say "unchanged"

    hook.start()

    assert hook.keys() == (public, private)


def test_keys_from_docker_secrets_rotate_like_environment_keys(hook):
    hook.start()
    public, private = _pair()
    hook.scope["handle_docker_secrets"] = lambda: {"BISCUIT_PUBLIC_KEY": public, "BISCUIT_PRIVATE_KEY": private}
    hook.monkeypatch.setitem(os.environ, "BISCUIT_PUBLIC_KEY", "")  # restored at teardown, so the hook's environ.update does not leak
    hook.monkeypatch.setitem(os.environ, "BISCUIT_PRIVATE_KEY", "")

    hook.start()

    assert hook.keys() == (public, private)


@pytest.mark.parametrize("which", ["BISCUIT_PUBLIC_KEY", "BISCUIT_PRIVATE_KEY"])
def test_half_a_pair_stops_the_start_and_leaves_the_files(hook, which):
    hook.start()
    before = hook.keys()
    public, private = _pair()
    hook.set_env(*((public, None) if which == "BISCUIT_PUBLIC_KEY" else (None, private)))

    with pytest.raises(SystemExit) as raised:
        hook.start()

    assert raised.value.code == 1
    assert "BISCUIT_PUBLIC_KEY" in hook.critical() and "BISCUIT_PRIVATE_KEY" in hook.critical()
    assert hook.keys() == before, "a failed rotation must not fall back to, or change, the old files"


def test_a_pair_whose_halves_do_not_match_stops_the_start(hook):
    hook.start()
    before = hook.keys()
    hook.set_env(_pair()[0], _pair()[1])

    with pytest.raises(SystemExit) as raised:
        hook.start()

    assert raised.value.code == 1
    assert "match" in hook.critical()
    assert hook.keys() == before


@pytest.mark.parametrize("bad", ["not-hex", "zz" * 32, "ed25519/00"])
def test_a_malformed_key_stops_the_start(hook, bad):
    hook.start()
    before = hook.keys()
    hook.set_env(_pair()[0], bad)

    with pytest.raises(SystemExit) as raised:
        hook.start()

    assert raised.value.code == 1
    assert hook.critical()
    assert hook.keys() == before


def test_a_malformed_key_on_a_fresh_volume_stops_the_start_instead_of_generating(hook):
    hook.set_env(_pair()[0], "not-hex")

    with pytest.raises(SystemExit):
        hook.start()

    assert not hook.public.exists() and not hook.private.exists(), "no silent fallback to generated keys"


def test_the_ui_and_the_api_accept_the_same_token_when_both_follow_the_environment(hook):
    """All-in-one: the same variables feed both services, so a token minted with the private key verifies on the UI's stored key."""
    hook.start()  # key files from an earlier start
    public, private = _pair()
    hook.set_env(public, private)

    hook.start()

    token = BiscuitBuilder('user("ci");').build(PrivateKey(private)).to_base64()
    Biscuit.from_base64(token, PublicKey(hook.public.read_text().strip()))


def test_concurrent_writers_never_expose_a_partial_key_file(hook):
    write = hook.scope["_write_secret_file"]
    target = hook.tmp_path / "shared"
    values = ["a" * 4000, "b" * 4000]
    write(target, values[0])
    stop = threading.Event()
    seen = []

    def writer(value):
        while not stop.is_set():
            write(target, value)

    writers = [threading.Thread(target=writer, args=(value,)) for value in values * 2]
    for thread in writers:
        thread.start()
    for _ in range(400):
        seen.append(target.read_text())
    stop.set()
    for thread in writers:
        thread.join()

    assert set(seen) <= set(values), "a reader saw an empty or half-written file"
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    assert sorted(path.name for path in hook.tmp_path.iterdir() if path.name.startswith(".shared")) == []


@pytest.mark.skipif(os.geteuid() == 0, reason="root ignores directory permissions")
def test_a_key_directory_that_is_not_writable_stops_the_start_and_leaves_the_files(hook):
    keys_dir = hook.tmp_path / "keys"
    keys_dir.mkdir()
    for name, file_name in (
        ("BISCUIT_PUBLIC_KEY_FILE", "public"),
        ("BISCUIT_PRIVATE_KEY_FILE", "private"),
        ("BISCUIT_PUBLIC_KEY_HASH_FILE", "public.hash"),
        ("BISCUIT_PRIVATE_KEY_HASH_FILE", "private.hash"),
    ):
        hook.scope[name] = keys_dir / file_name
    hook.start()
    before = {path.name: path.read_text() for path in keys_dir.iterdir()}
    hook.set_env(*_pair())

    keys_dir.chmod(0o555)
    try:
        with pytest.raises(SystemExit) as raised:
            hook.start()
    finally:
        keys_dir.chmod(0o755)

    assert raised.value.code == 1
    assert "Permission denied" in hook.critical(), "the operator must read why the rotation did not happen"
    assert {path.name: path.read_text() for path in keys_dir.iterdir()} == before, "no file changed and no temporary file is left"

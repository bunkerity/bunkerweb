#!/usr/bin/env python3
"""The files of the stored PRO and external plugins, for the API's extension loader.

The API keeps its own copy, extracted from the database, on every integration: the scheduler and the worker write their
plugin folders for themselves and a split API container shares none of them. One *generation* is one extraction. The
gunicorn master builds it before it forks (``on_starting``, ``on_reload``), so every worker loads the same files. Each
worker watches the database and asks the master to replace the workers (``SIGHUP``) when the stored plugins no longer
match the generation: a route is never added to or removed from a running app.

Only plugins that declare an ``api`` or ``db`` extension are kept. External ones are not even read unless
``PLUGIN_API_EXTENSIONS_ALLOW_EXTERNAL`` allows them.
"""

from contextlib import suppress
from fcntl import LOCK_EX, flock
from gzip import BadGzipFile
from io import BytesIO
from json import dumps, loads
from os import chmod, geteuid, getpid, getppid, kill, replace, sep
from pathlib import Path
from re import fullmatch
from shutil import rmtree
from signal import SIGHUP
from tarfile import TarError, open as tar_open
from tempfile import mkdtemp
from threading import Event, Thread
from time import time
from typing import List, Optional
from zlib import error as ZlibError

from common_utils import bytes_hash, safe_tar_extractall  # type: ignore
from plugin_extensions import CORE_PLUGINS_PATH, is_trusted, iter_extension_plugins, set_extension_roots  # type: ignore

PLUGIN_FILES_PATH = Path(sep, "var", "tmp", "bunkerweb", "api_plugins")

POLL_SECONDS = 10
# A reload that did not bring the workers up to date (database lost while the master read it) is asked for again after this long
RETRY_SECONDS = 60

# Workers inherit the publisher's PID and any failure that prevented it from updating the pointer.
_publisher: Optional[int] = None
_loaded: Optional[dict] = None
_incomplete = False


def _stored(db, with_data: bool = False) -> List[dict]:
    types = ["pro"] + (["external"] if is_trusted("external") else [])
    return [plugin for plugin_type in types for plugin in db.get_plugins(_type=plugin_type, with_data=with_data, only_enabled=True, with_settings=False)]


def fingerprint(plugins: List[dict]) -> str:
    return bytes_hash(dumps(sorted((p["id"], p["type"], p["checksum"] or "") for p in plugins)).encode("utf-8"), algorithm="sha256")


def current(base: Path = PLUGIN_FILES_PATH) -> Optional[dict]:
    """The published generation, or None."""
    try:
        return loads(base.joinpath("current").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _prepare(base: Path) -> None:
    base.mkdir(mode=0o700, parents=True, exist_ok=True)
    if base.is_symlink() or base.stat().st_uid != geteuid():
        raise PermissionError(f"{base} is not a folder of this user, refusing to extract plugins into it")
    base.chmod(0o700)


def _extract(plugin: dict, plugin_type: str, target: Path, logger) -> bool:
    """Write one stored plugin under ``target``; False when it has nothing for the API or must not be loaded."""
    data = plugin.get("data")
    if not data or bytes_hash(data, algorithm="sha256") != plugin["checksum"]:
        logger.error(f"The stored archive of plugin {plugin['id']} does not match its checksum, not loading its extensions")
        return False

    # One level at a time: `parents=True` would leave the parent to the umask
    target.parent.mkdir(mode=0o700, exist_ok=True)
    target.mkdir(mode=0o700)
    with tar_open(fileobj=BytesIO(data), mode="r:gz") as tar:
        safe_tar_extractall(tar, target)
        # Extraction adjusts some modes; the checksum of the loader's gate covers them
        for member in tar.getmembers():
            if member.isreg():
                chmod(target.joinpath(member.name), member.mode & 0o755)

    found = iter_extension_plugins(paths=[(target, plugin_type)], logger=logger, on_error=mark_incomplete)
    if not found:
        return False
    if len(found) != 1 or found[0].plugin_id != plugin["id"]:
        logger.error(f"The archive of plugin {plugin['id']} holds another plugin id, not loading its extensions")
        return False
    return bool(found[0].api or found[0].db)


def publish(db, logger, base: Path = PLUGIN_FILES_PATH) -> None:
    """Extract the stored plugins into a new generation and make it the current one. Raises when the database cannot be read."""
    global _publisher, _incomplete
    _publisher = getpid()
    _incomplete = False
    _prepare(base)
    plugins = _stored(db, with_data=True)
    generation = Path(mkdtemp(prefix="gen-", dir=base))
    roots = []
    for plugin in plugins:
        plugin_id = str(plugin["id"])
        plugin_type = "pro" if plugin["type"] == "pro" else "external"
        if not fullmatch(r"(?!\.)[\w.-]{1,64}", plugin_id):
            logger.error(f"Refusing the extensions of a plugin with an unsafe id: {plugin_id!r}")
            continue
        target = generation.joinpath(plugin_type, plugin_id)
        try:
            keep = _extract(plugin, plugin_type, target, logger)
        except Exception as e:
            logger.error(f"Couldn't extract plugin {plugin_id}, not loading its extensions: {e}")
            # safe_tar_extractall wraps member I/O failures in ValueError. Retry those and unknown failures, not invalid archives.
            cause = e.__cause__ if isinstance(e, ValueError) and e.__cause__ is not None else e
            if not isinstance(cause, (ValueError, TarError, BadGzipFile, EOFError, ZlibError)):
                mark_incomplete()
            keep = False
        if keep:
            roots.append([plugin_type, target.relative_to(base).as_posix()])
        else:
            rmtree(target, ignore_errors=True)
    _write_current(base, generation.name, "" if _incomplete else fingerprint(plugins), roots)


def publish_empty(base: Path = PLUGIN_FILES_PATH) -> None:
    """Serve no PRO or external extension until a later generation: the workers see a mismatch and ask for one."""
    _prepare(base)
    _write_current(base, "", "", [])


def _write_current(base: Path, generation: str, digest: str, roots: list) -> None:
    previous = (current(base) or {}).get("generation", "")
    temporary = base.joinpath("current.tmp")
    temporary.write_text(dumps({"generation": generation, "fingerprint": digest, "master": getpid(), "roots": roots}), encoding="utf-8")
    replace(temporary, base.joinpath("current"))
    # The workers being replaced still run from the previous generation: it goes at the next one
    for old in base.glob("gen-*"):
        if old.name not in (generation, previous):
            rmtree(old, ignore_errors=True)


def clear(base: Path = PLUGIN_FILES_PATH) -> None:
    """Forget what an earlier run of the API left."""
    for name in ("current", "current.tmp", "reload"):
        with suppress(OSError):
            base.joinpath(name).unlink()
    for old in base.glob("gen-*"):
        rmtree(old, ignore_errors=True)


def use_current(base: Path = PLUGIN_FILES_PATH) -> None:
    """Discover extensions in the published generation. Only a standalone process without one uses the default roots."""
    global _loaded
    generation = current(base)
    if _publisher is not None and (generation is None or generation.get("master") != _publisher):
        # A failed pointer write or read must neither disable the watcher nor fall back to the scheduler's plugin folders.
        generation = {"master": _publisher, "fingerprint": "", "roots": []}
    _loaded = generation
    if generation is None:
        return
    # The pointer is a file of this user: it never names a "core" root (no checksum gate) or a folder outside a generation
    roots = [
        (base.joinpath(path), plugin_type)
        for plugin_type, path in generation["roots"]
        if plugin_type in ("pro", "external") and path.startswith("gen-") and ".." not in path
    ]
    set_extension_roots([(CORE_PLUGINS_PATH, "core")] + roots)


def mark_incomplete() -> None:
    global _incomplete
    _incomplete = True


def request_reload(target: str, base: Path = PLUGIN_FILES_PATH) -> None:
    """Ask the master for new workers, once for all workers that see the same stored plugins."""
    _prepare(base)
    with base.joinpath("reload").open("a+", encoding="utf-8") as marker:
        flock(marker, LOCK_EX)
        marker.seek(0)
        asked = marker.read().split()
        if len(asked) == 2 and asked[0] == target and time() - float(asked[1]) < RETRY_SECONDS:
            return
        marker.truncate(0)
        marker.write(f"{target} {time()}")
        marker.flush()
        kill(getppid(), SIGHUP)


def start_watcher(get_db, logger, base: Path = PLUGIN_FILES_PATH) -> Optional[Event]:
    """Watch the stored plugins from a worker; None outside a gunicorn worker of the master that published the generation."""
    generation = _loaded
    # Only a child of the publishing master may signal its parent
    if generation is None or generation["master"] != getppid():
        return None
    built = "" if _incomplete else generation["fingerprint"]
    stop = Event()

    def watch() -> None:
        while not stop.wait(POLL_SECONDS):
            if generation["master"] != getppid():  # the master is gone, and so is anyone to ask
                return
            try:
                stored = fingerprint(_stored(get_db(log=False)))
                if stored != built:
                    logger.info("The stored plugins changed or loading was incomplete, asking for new API workers")
                    request_reload(stored, base)
            except Exception as e:
                logger.debug(f"Couldn't compare the stored plugins with the loaded ones: {e}")

    Thread(target=watch, name="bw-api-plugins", daemon=True).start()
    return stop

#!/usr/bin/env python3
"""The recovery state a control-plane worker keeps for each instance, and the one place that reads and writes it.

Two writers share it: the `push-configs` job (a full push, promoted once an instance's reload is confirmed) and the worker's
job-driven cache push (`worker/tasks.py`, which ships `/var/cache/bunkerweb` and reloads the instances outside `push-configs`).
Both must leave the state of an instance equal to what that instance was last sent and confirmed, or a later refused save
restores something older than what it runs. Layout, one directory per instance under a root (0700 everywhere):

    <root>/instances/<key>/{nginx,cache,custom_configs,plugins,pro_plugins}/   what the instance was sent
    <root>/instances/<key>/MANIFEST.json                                       written last: kinds, not_held, identity, source, time

Every function takes the root as an argument so each caller keeps its own, patchable, constant.

The two writers run in different processes. Whatever changes the root (a sweep, a build in `<key>.new`, a swap, a marker edit)
happens under `state_lock`, taken for one short step at a time; a directory a writer fills over a longer time (`open_capture`)
carries a lock of its own, so a sweep leaves it alone while its writer is running and removes it once that writer is dead.
"""

from contextlib import contextmanager, suppress
from datetime import datetime
from errno import EACCES, EAGAIN, EINVAL
from fcntl import LOCK_EX, LOCK_NB, flock
from json import dumps, loads
from os import O_CREAT, O_EXCL, O_NONBLOCK, O_NOFOLLOW, O_RDONLY, O_RDWR, O_WRONLY, close as os_close, fdopen, fstat, link as os_link, open as os_open
from os.path import lexists
from pathlib import Path
from re import compile as re_compile, escape as re_escape
from shutil import copy2 as shutil_copy2, copytree, rmtree
from stat import S_ISREG
from time import monotonic, sleep
from urllib.parse import quote, urlsplit
from uuid import uuid4

STATE_ROOT = Path("/var/lib/bunkerweb/accepted")
SHARED_KINDS = ("cache", "custom_configs", "plugins", "pro_plugins")
# The only names a manifest may give a directory of its state: they are turned into paths, archives and requests.
STATE_KINDS = ("nginx", *SHARED_KINDS)
SET_MANIFEST = "MANIFEST.json"
# How long a writer waits for `state_lock`. Everything done under it is short (a directory sweep, a rename, a few hard links),
# so a holder that does not let go inside this is stuck, and the waiter takes its safe path instead of waiting on it.
STATE_LOCK_WAIT = 30.0
# How long a writer waits for `publication_lock`. The holder spends it sending, reloading and (for the instances that refused)
# putting files back, with a 45 s readiness wait on top and the cache publication lock (up to 600 s) in the worst case; a
# writer that waited longer than this finds the other one stuck, and does nothing to the instances rather than interleave.
PUBLICATION_WAIT = 600.0
# A capture directory (`.capture-*`) holds a lock of its own for as long as its writer needs it: see `open_capture`.
CAPTURE_PREFIX = ".capture-"
CAPTURE_ALIVE = ".alive"
# `<key>.stale` beside a state says that it no longer describes what the instance runs and must not be restored from.
STALE_SUFFIX = ".stale"


class StateLockError(RuntimeError):
    """The state lock could not be taken (unopenable lock file, or still held when the wait ran out)."""


class StateRootError(StateLockError):
    """The state root or its `instances` directory is a symlink: nothing behind it is read, changed or swept, and no writer goes on."""


class CacheLinkError(RuntimeError):
    """A plugin directory of the live cache is a symlink: the run is refused on purpose, before anything is deleted or sent. Not a crash."""


# What a refused full push hands to the worker, which stores it as the reason of the run (`Jobs_runs.error`) in place of `Job exited with code 2`. The job
# cannot see its own run row (the worker writes it after the job has exited), so the line crosses through this module, which both import. One line, bounded.
REFUSAL_MAX_LENGTH = 500
_REFUSAL: list[str] = []


def note_refusal(line: str) -> None:
    """Record the line a refusal logged, right before the job exits 2. Job side."""
    _REFUSAL.append(line if len(line) <= REFUSAL_MAX_LENGTH else line[: REFUSAL_MAX_LENGTH - 3] + "...")


def take_refusal() -> str | None:
    """Take the line the job that just ran recorded, if any, and forget it. Worker side: always taken, so a line never reaches a later run."""
    line = _REFUSAL[-1] if _REFUSAL else None
    _REFUSAL.clear()
    return line


def resolved_below_parent(root: Path) -> Path:
    """Resolve the directory that holds ``root``, never ``root`` itself: a link planted AS the root stays a link, and `check_state_root` refuses it.

    The images link the parent (`/var/lib/bunkerweb` -> `/data/lib`); that indirection is trusted, only the root and what is below it are not.
    `cache_restore` resolves its state root the same way.
    """
    return root.parent.resolve() / root.name


def check_state_root(root: Path) -> None:
    """Refuse a state root, or its `instances` directory, that is a symlink. Raises `StateRootError`; a directory that does not exist yet passes.

    `is_dir()`, `iterdir()`, `chmod`, the sweep and a write below all follow a link, so `accepted -> <a recovery set elsewhere>` would have its
    manifest and saved configuration deleted, rewritten or read as the state of an instance. Every writer takes `state_lock` or
    `publication_lock` before it reads or changes anything, and `ensure_state_root` covers the path that takes neither, so the check lives in
    those three places and nowhere else. The error names the path only: no content of the state is read.
    """
    base = resolved_below_parent(root)
    for directory in (base, base.joinpath("instances")):
        if directory.is_symlink():
            raise StateRootError(
                f"{root.joinpath(directory.relative_to(base))} is a symlink: this worker does not use it as its recovery state directory "
                "and nothing behind it was read or changed. Replace the link with a real directory, or remove it, to keep recovery copies"
            )


def open_regular_nofollow(path: Path, *, exclusive: bool) -> int:
    """Create `path` owner only, or open the file already there for writing, WITHOUT following a link at the last component and never truncating.

    The one way a file is created below the state root. `open(path, "w")` and `Path.write_text` follow a link and truncate its target, so a link planted at
    a name this worker writes (a temporary, a marker) would redirect the write to any file the worker may write. Here a link (dangling or not) is refused
    (`O_NOFOLLOW`), `exclusive` also refuses anything that exists (`O_EXCL`), and what is opened must be a regular file: a directory, and a FIFO or a device
    (`O_NONBLOCK` keeps an open of one from waiting for a reader), are refused. Raises `OSError`; the caller owns the descriptor.
    """
    descriptor = os_open(path, O_WRONLY | O_CREAT | O_NOFOLLOW | O_NONBLOCK | (O_EXCL if exclusive else 0), 0o600)
    try:
        if not S_ISREG(fstat(descriptor).st_mode):
            raise OSError(EINVAL, f"{path} is not a regular file")
    except BaseException:
        os_close(descriptor)
        raise
    return descriptor


def open_regular_read(path: Path) -> int:
    """Open `path` read-only without following a link at the last component and WITHOUT blocking, and require a regular file. Raises `OSError`.

    `open(path)` on a FIFO with no writer waits for one, and the state is read under `state_lock` (the sweep, `confirmed_set`), so a FIFO planted at a
    name this worker reads would stall every writer behind that lock. `O_NONBLOCK` returns at once, and what is not a regular file is refused. The caller owns the descriptor.
    """
    descriptor = os_open(path, O_RDONLY | O_NOFOLLOW | O_NONBLOCK)
    try:
        if not S_ISREG(fstat(descriptor).st_mode):
            raise OSError(EINVAL, f"{path} is not a regular file")
    except BaseException:
        os_close(descriptor)
        raise
    return descriptor


def write_new_file(path: Path, text: str) -> None:
    """Write `text` to a file that must not exist yet, owner only, never through a link (see `open_regular_nofollow`)."""
    with fdopen(open_regular_nofollow(path, exclusive=True), "w", encoding="utf-8") as handle:
        handle.write(text)


def lock_path(root: Path) -> Path:
    """Where the lock of the state root lives: beside it, never inside, so that no sweep of the root can delete it."""
    return root.with_name(root.name + ".lock")


@contextmanager
def state_lock(root: Path, timeout: float | None = None, poll: float = 0.05):
    """Serialize every change of the state root across the writers that share it: `push-configs` and the job-driven cache push.

    An exclusive `flock` on `<root>.lock` (owner only), taken non-blocking in a bounded poll. The kernel drops it with the
    file descriptor, so a holder that dies (even by SIGKILL) never leaves it held and there is nothing to expire or clean up.
    The two writers run in different processes, and two opens of the file conflict even within one process, so the lock
    also serializes threads. It is held only for short steps and never while waiting for another lock or a network answer, so
    it cannot take part in a deadlock with `cache_publication_lock`: the job-driven push takes this one and lets go of it
    before it takes that one, and `push-configs` never holds it when it takes that one. Not re-entrant: do not nest it.
    Raises `StateLockError` when it cannot be taken inside `timeout` (`STATE_LOCK_WAIT` by default).
    """
    check_state_root(root)
    with _exclusive(lock_path(root), STATE_LOCK_WAIT if timeout is None else timeout, poll):
        yield


def publication_lock_path(root: Path) -> Path:
    """Where the publication lock lives: beside the root, like `lock_path`."""
    return root.with_name(root.name + ".publish")


@contextmanager
def publication_lock(root: Path, timeout: float | None = None, poll: float = 0.05):
    """Make ONE writer at a time own the whole of a publication: send the instances their files, reload them, record the state.

    `state_lock` covers one short step. The recorded state of an instance has to equal what that instance last CONFIRMED, and
    two writers that interleave their sends and reloads cannot be ordered afterwards: the generation token a reload answers
    with is random and local to the instance, so nothing compares one writer's token to the other's. So the steps are not
    interleaved: `push-configs` holds this for the length of its publication (before it reads the states it may restore,
    until the candidate is confirmed or the accepted files are back), and each round of the worker's job-driven cache push
    holds it from its capture until its states are settled. Whoever comes second waits and then starts from the state the first
    one left. Same `flock` mechanism as `state_lock` (dropped by the kernel with the descriptor, SIGKILL included), a file of
    its own so that the short `state_lock` steps taken inside it never wait on it. Lock order, everywhere: this one, then the
    cache publication lock, then `state_lock`; nothing takes this one while holding either of the others.
    Raises `StateLockError` when it cannot be taken inside `timeout` (`PUBLICATION_WAIT` by default).
    """
    check_state_root(root)
    with _exclusive(publication_lock_path(root), PUBLICATION_WAIT if timeout is None else timeout, poll):
        yield


@contextmanager
def _exclusive(path: Path, wait: float, poll: float):
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        descriptor = os_open(path, O_RDWR | O_CREAT, 0o600)
    except OSError as exc:
        raise StateLockError(f"cannot open {path}: {exc}") from exc
    try:
        deadline = monotonic() + wait
        while True:
            try:
                flock(descriptor, LOCK_EX | LOCK_NB)
                break
            except OSError as exc:
                if exc.errno not in (EAGAIN, EACCES):
                    raise StateLockError(f"cannot lock {path}: {exc}") from exc
                if monotonic() >= deadline:
                    raise StateLockError(f"{path} is still held after {wait:g}s") from exc
                sleep(poll)
        yield
    finally:
        os_close(descriptor)


class Capture:
    """A directory under the state root a writer fills and sends from, protected from a sweep for as long as it is held."""

    def __init__(self, path: Path, descriptor: int):
        self.path = path
        self._descriptor = descriptor
        # What the writer notes under its lock about the states it will promote into (see `state_stamp`).
        self.stamps: dict = {}

    def release(self) -> None:
        """Remove the directory and let go of its lock. Safe to call twice."""
        rmtree(self.path, ignore_errors=True)
        if self._descriptor is not None:
            os_close(self._descriptor)
            self._descriptor = None


def open_capture(root: Path, name: str) -> Capture:
    """Create `<root>/.capture-<name>-<id>` owner only and lock it. The caller holds `state_lock`.

    The directory holds an exclusive `flock` on its own `.alive` file until `release`: `sweep_root`, which removes what an
    interrupted run left behind, skips a capture whose lock is held and removes one whose holder died. Created under
    `state_lock` and swept under it, so a sweep never sees a capture that exists but is not yet locked.
    """
    ensure_state_root(root)
    path = root.joinpath(f"{CAPTURE_PREFIX}{name}-{uuid4().hex}")
    path.mkdir(mode=0o700)
    try:
        # Exclusive and never through a link, even in the directory just made: a link planted in it must not take the lock of, or create, another file.
        descriptor = open_regular_nofollow(path.joinpath(CAPTURE_ALIVE), exclusive=True)
    except OSError:
        rmtree(path, ignore_errors=True)
        raise
    try:
        flock(descriptor, LOCK_EX)
    except OSError:
        os_close(descriptor)
        rmtree(path, ignore_errors=True)
        raise
    return Capture(path, descriptor)


def capture_is_live(directory: Path) -> bool:
    """Whether another holder still has this capture locked (its writer is running)."""
    try:
        # Read-only, never through a link and never waiting on a FIFO: a `.alive` that points elsewhere must not lock, or hold alive a capture because
        # of, another file, and only a regular file carries the lock of a writer. The sweep calls this while it holds `state_lock`.
        descriptor = open_regular_read(directory.joinpath(CAPTURE_ALIVE))
    except OSError:
        return False
    try:
        flock(descriptor, LOCK_EX | LOCK_NB)
    except OSError:
        return True
    finally:
        os_close(descriptor)
    return False


def instance_key(hostname) -> str:
    """The directory name one instance's recovery state lives under: its hostname, as `host_of`/the database give it.

    Quoted, and the dots too, so that no hostname can name `.`, `..` or climb out of the state directory, and so that two
    different hostnames never share a key (`%` is itself quoted).
    """
    key = quote(str(hostname), safe="").replace(".", "%2E")
    # An empty hostname would name the directory of all the states; "%EMPTY" cannot be produced by quoting anything (`%E` needs two hex digits).
    return key or "%EMPTY"


def instance_identity(instance) -> str:
    """What tells an instance from another that was later registered under the same hostname (delete, then add again)."""
    return f"{instance.get('hostname')}|{instance.get('creation_date')}"


def host_of(api) -> str:
    """The key `ApiCaller.send_to_apis` files this instance's answer under."""
    try:
        return urlsplit(api.endpoint).hostname or api.endpoint
    except Exception:
        return api.endpoint.replace("http://", "").replace("https://", "").split(":")[0]


def set_path(root: Path, instance) -> Path:
    return root.joinpath("instances", instance_key(instance.get("hostname", "unknown")))


def ensure_state_root(root: Path) -> None:
    """The directory every piece of recovery material lives under: owner only, before anything is written into it. Never through a link."""
    check_state_root(root)
    root.parent.mkdir(parents=True, exist_ok=True)
    for directory in (root, root.joinpath("instances")):
        directory.mkdir(mode=0o700, exist_ok=True)
        directory.chmod(0o700)


def read_manifest(directory: Path) -> dict | None:
    """The manifest of a state, or None when it is missing, unreadable, not an object, or not a regular file (a link or a FIFO is no manifest)."""
    try:
        with fdopen(open_regular_read(directory.joinpath(SET_MANIFEST)), encoding="utf-8") as handle:
            manifest = loads(handle.read())
    except (OSError, ValueError):
        return None
    return manifest if isinstance(manifest, dict) else None


def listed_kinds(manifest: dict) -> list[str] | None:
    """The kinds a manifest lists, or None when the manifest cannot be trusted to name directories of its state.

    Every kind is exactly `nginx` or one of `SHARED_KINDS`, and `nginx` is among them; `not_held`, when present, is a list of such names too, none of which is also
    in `kinds` (a kind is held or it is not: a restore never sends one the manifest says it lacks). An absent `not_held` is valid (a state an older build kept), a
    `null` one is not. A name with a separator or `..`, an absolute path, an empty or unknown word, or a value that is not a string is none of them, so it is
    never joined to a path.
    """
    kinds = manifest.get("kinds")
    if not isinstance(kinds, list) or "nginx" not in kinds or not all(isinstance(kind, str) and kind in STATE_KINDS for kind in kinds):
        return None
    if "not_held" in manifest:
        not_held = manifest["not_held"]
        if not isinstance(not_held, list) or not all(isinstance(kind, str) and kind in STATE_KINDS and kind not in kinds for kind in not_held):
            return None
    return kinds


def kind_directory(directory: Path, manifest: dict, kind: str) -> Path | None:
    """`directory/kind` when the manifest lists that kind and it is a real directory, not a link; otherwise None.

    What a reader of a state must ask before it sends, copies or lists a kind: `is_dir()` alone follows a link, and says nothing of what the manifest lists.
    """
    kinds = listed_kinds(manifest)
    if kinds is None or kind not in kinds:
        return None
    path = directory.joinpath(kind)
    return path if path.is_dir() and not path.is_symlink() else None


def has_configuration(directory: Path, manifest: dict) -> bool:
    """Whether the state holds the instance's own configuration: a listed, real `nginx` directory with a regular `variables.env` (never a link)."""
    if kind_directory(directory, manifest, "nginx") is None:
        return False
    variables = directory.joinpath("nginx", "variables.env")
    return variables.is_file() and not variables.is_symlink()


def names_instance(manifest: dict, instance) -> bool:
    """Whether the manifest says the state is the one of this very instance (hostname and creation date)."""
    return manifest.get("identity") == instance_identity(instance)


# The one temporary our own code leaves in a state directory: `forget_cache` writes `<manifest>.<uuid4 hex>.tmp` and renames it over the manifest. Every other
# writer works in a `.new` or `.old` directory beside the state, never inside it, so nothing else is expected there besides the kinds and the manifest.
_MANIFEST_TEMPORARY = re_compile(rf"{re_escape(SET_MANIFEST)}\.[0-9a-f]{{32}}\.tmp")


def _ours(name: str) -> bool:
    return name == SET_MANIFEST or _MANIFEST_TEMPORARY.fullmatch(name) is not None


def _printable(name: str) -> str:
    """A name as one safe piece of a log line: a control character, a newline or a line separator is shown escaped (`\\n`, `\\x1b`), never written."""
    return "".join(char if char.isprintable() else char.encode("unicode_escape").decode("ascii") for char in name)


def unlisted_entries(directory: Path, manifest: dict) -> list[str]:
    """What the state directory holds besides its manifest, our own manifest temporary and the kinds the manifest lists: a name a restore skips, never sends.

    Sorted; links included. Only the exact manifest and the exact temporary of `forget_cache` are left out: a look-alike (`MANIFEST.json.backup`) is named.
    """
    listed = listed_kinds(manifest) or []
    try:
        return sorted(entry.name for entry in directory.iterdir() if not _ours(entry.name) and entry.name not in listed)
    except OSError:
        return []


def unlisted_warning(hostname, entries: list[str]) -> str:
    """The one line a restore logs for the entries of `unlisted_entries` (names only, at most five, no content, escaped so that a name cannot split the line)."""
    names = ", ".join(_printable(name) for name in entries[:5]) + (f" and {len(entries) - 5} more" if len(entries) > 5 else "")
    return f"The recovery copy of {hostname} holds entries its manifest does not list: {names}. They were not sent"


def _has_identity(manifest: dict) -> bool:
    """Whether the manifest carries an identity of the shape `instance_identity` writes (`<hostname>|<creation date>`): a string with its separator."""
    identity = manifest.get("identity")
    return isinstance(identity, str) and "|" in identity


def foreign_state(root: Path, instance) -> bool:
    """Whether the directory kept for this instance holds a recovery copy that names another one (another hostname's files, or the same hostname registered
    again), so that it is present but not used. A missing, unreadable or linked directory is not such a copy: it is no copy at all, and a manifest without a
    valid identity is not one either (`unusable_state`): it names nobody."""
    directory = set_path(root, instance)
    if directory.is_symlink():
        return False
    manifest = read_manifest(directory)
    return manifest is not None and _has_identity(manifest) and not names_instance(manifest, instance)


def unusable_state(root: Path, instance) -> bool:
    """Whether the directory kept for this instance holds a manifest that cannot say whose it is: not valid JSON, not an object, not a regular file (a link, a
    FIFO), or without a valid identity. Present but unreadable, so neither a first install nor another instance's copy."""
    directory = set_path(root, instance)
    if directory.is_symlink():
        return False
    manifest = read_manifest(directory)
    if manifest is not None:
        return not _has_identity(manifest)
    return lexists(directory.joinpath(SET_MANIFEST))


def open_state(directory: Path, instance) -> dict | None:
    """The manifest of the state at `directory` when it may be sent to `instance`, read once; None when it may not be.

    What a restore asks before it decides anything about a state it found earlier: the path is still a real directory (a link is never followed to another
    state), its manifest is valid (`listed_kinds`) and names this instance (`names_instance`, the comparison `confirmed_set` makes). The caller uses the manifest
    returned for every decision up to its last send and reads it no more: a second read could be of another state. A directory that is not one has no manifest.
    """
    if directory.is_symlink():
        return None
    manifest = read_manifest(directory)
    if manifest is None or listed_kinds(manifest) is None or not names_instance(manifest, instance):
        return None
    return manifest


def confirmed_set(root: Path, instance) -> Path | None:
    """The last state confirmed for ONE instance, or None when there is none for it.

    A set is complete only when the manifest exists, names this very instance (hostname and creation date) and every kind it
    lists is there, so a copy cut short by a crash or a clean of the disk, or one left by an instance that was deleted and
    registered again, reads as "no set", never as a smaller one.
    """
    directory = set_path(root, instance)
    if stale_path(root, instance).exists():
        return None
    manifest = read_manifest(directory)
    if manifest is None or not names_instance(manifest, instance):
        return None
    return directory if _is_whole(directory, manifest) else None


def _is_whole(directory: Path, manifest: dict) -> bool:
    """Whether every kind the manifest lists is there, with the instance's own configuration among them.

    The directory and each kind must be real directories: a link planted for either is no state (it would be read, and `forget_cache` would
    rewrite and empty what it points to). A kind that is not `nginx` or one of `SHARED_KINDS` makes it no state (`listed_kinds`): this is the one
    validation every reader goes through, so a manifest string is never joined to a path before it has passed here.
    """
    kinds = listed_kinds(manifest)
    if directory.is_symlink() or kinds is None:
        return False
    if not all(kind_directory(directory, manifest, kind) is not None for kind in kinds):
        return False
    return has_configuration(directory, manifest)


def stale_path(root: Path, instance) -> Path:
    path = set_path(root, instance)
    return path.with_name(path.name + STALE_SUFFIX)


def mark_stale(root: Path, instance) -> bool:
    """Say that the state of `instance` no longer describes what it runs, without taking the state lock.

    For a writer that could not take the lock inside its bound and therefore could not promote what its instance now runs:
    the older state must not be restored as if it were current, and it cannot be edited or removed without the lock. The
    marker is one new file (atomic, idempotent), read by `confirmed_set` as "no state": the next run warns that this worker
    holds no recovery copy of it, and the next confirmed full push replaces the state and removes the marker. It is created without following a
    link and an existing marker is not truncated: a marker that is a link or a directory is no marker, and the caller is told it could not be written.
    """
    try:
        ensure_state_root(root)
        os_close(open_regular_nofollow(stale_path(root, instance), exclusive=False))
    except (OSError, StateRootError):
        return False
    return True


def state_stamp(root: Path, instance) -> str | None:
    """When the current state of `instance` was written (its manifest's `at`), to tell later that another writer replaced it."""
    directory = confirmed_set(root, instance)
    manifest = read_manifest(directory) if directory is not None else None
    return manifest.get("at") if manifest else None


def sweep_root(root: Path) -> list[str]:
    """What an interrupted run left in the state root goes, after the last complete state it protected is put back. Caller holds `state_lock`.

    First, per instance: a swap (`install_set`) that stopped between its two renames leaves the old state as `<key>.old` and
    no `<key>`. When the final directory is missing or incomplete and the `.old` beside it is a whole state of that very
    instance (manifest present, its identity names the instance this directory is for, every kind listed there, its own
    configuration among them), it is renamed back before anything is removed. A `.old` beside a whole final directory is
    superseded and goes, as is every `.new`. Then the rest of the root: captures whose writer is gone, the layout of earlier
    builds, stray files. A capture whose lock is held belongs to a writer that is running (a job-driven round between its
    capture and its promotion) and stays. Returns the keys that were recovered from `.old`.
    """
    recovered = []
    instances = root.joinpath("instances")
    if instances.is_dir():
        for old in sorted(instances.iterdir()):
            if not old.name.endswith(".old") or not old.is_dir():
                continue
            final = old.with_name(old.name[: -len(".old")])
            if _is_whole_state_of(final, final.name):
                continue
            if _is_whole_state_of(old, final.name):
                _remove(final)
                old.replace(final)
                recovered.append(final.name)
        for state in instances.iterdir():
            # `instances/` holds one directory per state, its `.new` and `.old`, and one regular file per stale marker (`<key>.stale`,
            # `mark_stale`): the marker stays, it is what keeps an older state from being restored. Anything else that is not a
            # directory is no state of ours.
            if state.name.endswith(STALE_SUFFIX) and state.is_file():
                continue
            if state.name.endswith((".new", ".old")) or state.is_symlink() or not state.is_dir():
                _remove(state)
    for entry in root.iterdir():
        if entry.name == "instances" and entry.is_dir():
            continue
        # A link to a directory is no capture: asking it whether it is live would open files behind it, and `rmtree` refuses it, so it is unlinked.
        if entry.is_dir() and not entry.is_symlink():
            if entry.name.startswith(CAPTURE_PREFIX) and capture_is_live(entry):
                continue
            rmtree(entry, ignore_errors=True)
        else:
            with suppress(OSError):
                entry.unlink()
    return recovered


def _remove(path: Path) -> None:
    """Remove a directory tree or a single file (`rmtree` alone leaves a regular file where it was)."""
    if path.is_dir() and not path.is_symlink():
        rmtree(path, ignore_errors=True)
    else:
        with suppress(OSError):
            path.unlink()


def _is_whole_state_of(directory: Path, key: str) -> bool:
    """Whether `directory` is a complete state that belongs to the instance whose directory name is `key`.

    The creation date in the identity is a property of the registry row and is checked, as always, when the state is read
    for an instance (`confirmed_set`); here the hostname in it has to map to `key`, so a directory is never given the state
    of another instance.
    """
    manifest = read_manifest(directory)
    if manifest is None or not isinstance(manifest.get("identity"), str):
        return False
    if instance_key(manifest["identity"].rsplit("|", 1)[0]) != key:
        return False
    return _is_whole(directory, manifest)


def link_or_copy(source, destination, *, follow_symlinks=True):
    """Copy a file into a set as a hard link when the filesystem allows (the captured files are never written to again)."""
    try:
        os_link(source, destination, follow_symlinks=False)
    except OSError:
        shutil_copy2(source, destination, follow_symlinks=follow_symlinks)
    return destination


def install_set(staging: Path, final: Path, instance, kinds: list[str], source: str, not_held: tuple[str, ...] = ()) -> None:
    """Make `staging` the state of `instance`: manifest last, then swap in with the old one kept until the new one is in place.

    The caller holds `state_lock`. A worker that stops between the two renames leaves `<key>.old` and no `<key>`: `sweep_root`
    puts that state back before it removes anything.

    `not_held` names the kinds the instance holds that this set could not capture (the cache, once `forget_cache` dropped it,
    or in a set an older build kept without one): a restore from it is incomplete and says so.
    """
    staging.chmod(0o700)
    manifest = {
        "kinds": kinds,
        "not_held": list(not_held),
        "identity": instance_identity(instance),
        "source": source,
        "at": datetime.now().astimezone().isoformat(),
    }
    write_new_file(staging.joinpath(SET_MANIFEST), dumps(manifest))
    previous = final.with_name(final.name + ".old")
    rmtree(previous, ignore_errors=True)
    if final.exists():
        final.replace(previous)
    staging.replace(final)
    rmtree(previous, ignore_errors=True)
    # A stale marker described the state this one replaces (see `mark_stale`).
    final.with_name(final.name + STALE_SUFFIX).unlink(missing_ok=True)


def promote_cache(root: Path, instance, cache: Path) -> bool:
    """Make `cache` (a copy of what the instance was just sent at `/cache`, its reload confirmed) the cache of its state.

    Only an instance that HAS a state gets one: a cache alone is not a state (no configuration to restore it with), so for an
    instance with none this does nothing and returns False. The other kinds are carried over as they are, hard-linked into a
    staging directory, and the set is swapped in whole, so a restore never sees half of an update. A state that listed the
    cache as not held now holds one. The caller holds `state_lock`. False when the set could not be built: the older one is then marked
    as not holding the cache (`forget_cache`), because it predates what the instance runs and must not be restored as if it
    were current.
    """
    current = confirmed_set(root, instance)
    if current is None:
        return False
    staging = current.with_name(current.name + ".new")
    rmtree(staging, ignore_errors=True)
    try:
        staging.mkdir(mode=0o700, parents=True)
        # The manifest is read again after `confirmed_set` validated one: this read must still be a valid manifest of THIS instance before it becomes the source
        # and the destination of a copy, or the state of another instance swapped in between would be stamped with this one's identity.
        manifest = open_state(current, instance)
        if manifest is None:
            raise ValueError("the state is no longer the valid state of this instance")
        listed = listed_kinds(manifest) or []
        kinds = [kind for kind in listed if kind != "cache" and kind_directory(current, manifest, kind) is not None]
        for kind in kinds:
            copytree(current.joinpath(kind), staging.joinpath(kind), symlinks=True, copy_function=link_or_copy)
        copytree(cache, staging.joinpath("cache"), symlinks=True, copy_function=link_or_copy)
        kinds.append("cache")
        not_held = tuple(kind for kind in manifest.get("not_held") or [] if kind != "cache")
        install_set(staging, current, instance, kinds, f"{manifest.get('source', 'confirmed reload')}; cache from a job push", not_held)
    except (OSError, ValueError):
        rmtree(staging, ignore_errors=True)
        forget_cache(root, instance)
        return False
    return True


def forget_cache(root: Path, instance) -> None:
    """Record that the state of `instance` no longer holds the cache the instance runs: a restore from it reports itself incomplete.

    The older cache is removed with the manifest entry, never kept: restoring it would silently put an older cache over a
    newer accepted one, which is exactly what this is for. Best effort: a state that cannot be rewritten is removed, so the next
    run finds no recovery copy for the instance and warns. The caller holds `state_lock`.
    """
    current = confirmed_set(root, instance)
    if current is None:
        return
    manifest = read_manifest(current)
    if manifest is None or not names_instance(manifest, instance):  # read again after `confirmed_set`: a state that is another instance's now is not rewritten
        return
    try:
        listed = listed_kinds(manifest)  # read again after `confirmed_set` validated one: a manifest that is no longer valid is removed with its state, below
        if listed is None:
            raise OSError(EINVAL, "the manifest of the state names a kind that is not one")
        manifest["kinds"] = [kind for kind in listed if kind != "cache"]
        manifest["not_held"] = sorted({*(manifest.get("not_held") or []), "cache"})
        # A name nobody can have planted, created exclusively and without following a link, then renamed over the manifest.
        temporary = current.joinpath(f"{SET_MANIFEST}.{uuid4().hex}.tmp")
        write_new_file(temporary, dumps(manifest))
        temporary.replace(current.joinpath(SET_MANIFEST))
        rmtree(current.joinpath("cache"), ignore_errors=True)
    except OSError:
        rmtree(current, ignore_errors=True)

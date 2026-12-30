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

import os
from contextlib import contextmanager, suppress
from datetime import datetime
from errno import EACCES, EAGAIN, EINVAL, ELOOP, ENOENT, ENOTDIR, ENXIO, EISDIR, errorcode
from fcntl import LOCK_EX, LOCK_NB, flock
from hashlib import sha256
from io import BufferedIOBase, BytesIO
from json import dumps, loads
from os import (
    O_CLOEXEC,
    O_CREAT,
    O_DIRECTORY,
    O_EXCL,
    O_NONBLOCK,
    O_NOFOLLOW,
    O_RDONLY,
    O_RDWR,
    O_WRONLY,
    close as os_close,
    fdopen,
    fstat,
    open as os_open,
)
from os.path import lexists
from pathlib import Path
from re import DOTALL, compile as re_compile, escape as re_escape
from shutil import copy2 as shutil_copy2, copystat as shutil_copystat, rmtree
from stat import S_IMODE, S_ISDIR, S_ISFIFO, S_ISLNK, S_ISREG
from tarfile import DIRTYPE, FIFOTYPE, LNKTYPE, REGTYPE, SYMTYPE, TarFile, TarInfo, open as tar_open
from time import monotonic, sleep, time
from typing import NamedTuple
from urllib.parse import quote, unquote, urlsplit
from uuid import uuid4
from zlib import compressobj

try:  # the owner names a tar member carries, as `TarFile.gettarinfo` fills them
    import grp
    import pwd
except ImportError:  # pragma: no cover - not on the platforms this runs on
    grp = pwd = None

STATE_ROOT = Path("/var/lib/bunkerweb/accepted")
SHARED_KINDS = ("cache", "custom_configs", "plugins", "pro_plugins")
# The only names a manifest may give a directory of its state: they are turned into paths, archives and requests.
STATE_KINDS = ("nginx", *SHARED_KINDS)
SET_MANIFEST = "MANIFEST.json"
# How long a writer waits for `state_lock`. Everything done under it is short (a directory sweep, a rename, a few hard links),
# so a holder that does not let go inside this is stuck, and the waiter takes its safe path instead of waiting on it.
STATE_LOCK_WAIT = 30.0
# How long a writer waits for `publication_lock`. The holder spends it sending, reloading and (for the instances that refused)
# putting files back, with a readiness wait of up to 120 s on top and the cache publication lock (up to 600 s) in the worst case; a
# writer that waited longer than this finds the other one stuck, and does nothing to the instances rather than interleave.
PUBLICATION_WAIT = 600.0
# A capture directory (`.capture-*`) holds a lock of its own for as long as its writer needs it: see `open_capture`.
CAPTURE_PREFIX = ".capture-"
CAPTURE_ALIVE = ".alive"
# `<key>.gen` beside a state is its ELIGIBILITY RECORD: the one generation of that host that may be put back, see `Record`.
RECORD_SUFFIX = ".gen"
# A record is written through a temporary of this shape (`<key>.gen.<32 hex>.tmp`) and renamed over the record. A killed writer leaves one; the sweep removes it once it is this old (a
# live writer holds it for a few milliseconds).
_RECORD_TEMPORARY = re_compile(r"[^.]+\.gen\.[0-9a-f]{32}\.tmp")
_STRAY_TEMPORARY_AGE = 3600.0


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


def _one_line(line: str, limit: int = REFUSAL_MAX_LENGTH) -> str:
    """The text as ONE line of at most `limit` characters: a newline or a control character is shown escaped (`_printable`), and a longer text is cut with `...`."""
    line = _printable(line)
    return line if len(line) <= limit else line[: limit - 3] + "..."


def note_refusal(line: str) -> None:
    """Record the line a refusal logged, right before the job exits 2. Job side. Stored as one line (`_one_line`)."""
    _REFUSAL.append(_one_line(line))


def take_refusal() -> str | None:
    """Take the line the job that just ran recorded, if any, and forget it. Worker side: always taken, so a line never reaches a later run.

    Several lines noted in one run give the FIRST: the cause comes before its consequences (a configuration that could not be prepared, then the capture that held links).
    """
    line = _REFUSAL[0] if _REFUSAL else None
    _REFUSAL.clear()
    return line


# What a run that SUCCEEDED wants to say besides that: the recovery copy of an instance could not be kept. Nothing is owed (the push was applied), so it is not a deferral
# and does not take `JOB_DEFERRAL_PREFIX`, which the web UI renders as "waiting for an instance". Same crossing as the refusal (the job cannot see its own run row), same bound.
NOTICE_PREFIX = "notice: "
_NOTICE: list[str] = []


class Notice(str):
    """A notice line that remembers what its at-risk part is made of (`at_risk`: the hosts whose older copy may still be put back, the cause said of them, the wording `cache`), so that a row
    which has less room than the line (a failed row: its own failure comes first) formats THAT part again into what is left, and never cuts it (`fitted_at_risk`). A plain `str` has no structure.
    """

    at_risk: tuple | None

    def __new__(cls, text: str, at_risk: tuple | None = None):
        instance = super().__new__(cls, text)
        instance.at_risk = at_risk
        return instance


def note_notice(line: str) -> None:
    """Record a line for the run row of a run that is about to succeed. Job side, or the cache round's. One line, bounded (`_one_line`)."""
    text = _one_line(line)
    at_risk = getattr(line, "at_risk", None)
    _NOTICE.append(Notice(text, at_risk) if at_risk is not None and text == line else text)


def take_notice() -> str | None:
    """Take the notice recorded since the last take, if any, and forget it, and with it what the rounds of the run tracked (`track_unkept_caches`). Worker side: always taken, so a line never reaches a later run."""
    line = _NOTICE[-1] if _NOTICE else None
    _NOTICE.clear()
    _UNKEPT.clear()
    return line


# Set by the worker's cache round once the broker holds the debt of its push (`bw:reload_owed`, written and acknowledged): the only thing that lets the run row say `deferred: `, which
# promises a retry. A failure that never reached that write (a broker that errors before the lease, a debt write that failed) has no such promise to make. Module state like the slots above.
_OWED: list = []


def note_owed() -> None:
    """Record that the push this round owed is now recorded as owed in the broker. Worker side, right after that write succeeded."""
    _OWED.append(True)


def take_owed() -> bool:
    """Whether the push is recorded as owed since the last take, and forget it. Worker side: always taken, so it never reaches a later run."""
    owed = bool(_OWED)
    _OWED.clear()
    return owed


# The recovery copies that the cache rounds of ONE run could not update, per host, with why: a later round clears a host only when it updated that host's own copy.
_UNKEPT: dict = {}


def track_unkept_caches(updated: list, unkept: list) -> None:
    """One cache round's outcome per host: `updated` hosts had their copy brought up to date (or superseded by a newer state), `unkept` is `(host, cause)` for the ones that could not.

    The notice slot then holds one line for the hosts still without an updated copy at this point of the run (none: no notice). A host that is in neither list (it did not confirm in this
    round) keeps what an earlier round said of it. Cleared with the slot (`take_notice`), at the start and the end of a run. Worker side.
    """
    for host in updated:
        _UNKEPT.pop(str(host), None)
    for host, cause in unkept:
        _UNKEPT[str(host)] = cause
    _NOTICE.clear()
    if _UNKEPT:
        note_notice(_copy_notices(_UNKEPT, cache=True))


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


def open_regular_read(path: Path | str, *, dir_fd: int | None = None) -> int:
    """Open `path` read-only without following a link at the last component and WITHOUT blocking, and require a regular file. Raises `OSError`.

    With `dir_fd` the path is read relative to that open directory (a bare name), so what is read is below the directory that was opened, not below whatever the
    path of that directory names by now.

    `open(path)` on a FIFO with no writer waits for one, and the state is read under `state_lock` (the sweep, `confirmed_set`), so a FIFO planted at a
    name this worker reads would stall every writer behind that lock. `O_NONBLOCK` returns at once, and what is not a regular file is refused. The caller owns the descriptor.
    """
    descriptor = os_open(path, O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC, dir_fd=dir_fd)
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


# ── a state opened once, and archived through the descriptors that were checked ─────────────────────────────────────────────────────────────────────────
#
# A restore used to check a state by path (`open_state`, `kind_directory`) and send it by path (`ApiCaller.send_files` archived `realpath(path)`): a kind
# directory, or the whole state directory, replaced by a link between the two was followed, and what the link pointed to went to the instance. The state is
# now opened ONCE (`StateTree.open`: every name below the trusted parent with `O_DIRECTORY | O_NOFOLLOW`), the manifest and the kinds are read and checked
# through those descriptors, and the archive is built by walking them (`PinnedDirectory.archive`): a path is never resolved again, so a swap of any path
# afterwards changes nothing that is read. What stays open is a writer with the worker's uid changing the CONTENT of a file of the checked tree while it is read.


# The most links one resolution may follow, as the kernel's own bound (`MAXSYMLINKS`): a longer chain, or a cycle, is not archived.
MAX_LINK_HOPS = 40


def _bad_link_target(target: str) -> bool:
    return not target or target.startswith("/") or "\x00" in target


def _link_stays_inside(model: dict, relative: str, target: str) -> bool:
    """Whether the link at `relative` (below the kind) still ends below the kind once it is followed through the members the walk found.

    `model` maps every path of the walk below the kind to `(type, link target)`, type being `dir`, `file`, `fifo` or `link`. The target is resolved component by
    component the way the receiving instance will: a link met on the way is replaced by its own target, relative to the directory that holds it, and a `..`
    pops the directory reached so far, so `a -> dir/b/../x` with `dir/b -> ..` is seen to climb out (its text alone does not). A resolution fails when it
    climbs above the kind, meets an absolute target, or follows more than `MAX_LINK_HOPS` links (a cycle). Where a component is not a member (a link that
    points at nothing, a name the walk refused, a file) nothing is found below it any more, so what is left of the target is only read as text: it must still
    stay inside, which is what the check always did for a link that points at nothing. Let's Encrypt keeps `live/<name>/fullchain.pem -> ../../archive/<name>/fullchain1.pem`
    in the cache: a relative link that stays inside is what our own writers produce, and it is archived as the link it is (never opened).
    """
    if _bad_link_target(target):
        return False
    stack = relative.split("/")[:-1]
    pending = target.split("/")
    hops = 0
    while pending:
        part = pending.pop(0)
        if part in ("", "."):
            continue
        if part == "..":
            if not stack:
                return False
            stack.pop()
            continue
        entry = model.get("/".join([*stack, part]))
        if entry is not None and entry[0] == "link":
            hops += 1
            if hops > MAX_LINK_HOPS or _bad_link_target(entry[1]):
                return False
            pending = entry[1].split("/") + pending
            continue
        stack.append(part)
    return True


def _tar_info_of_entry(tf: TarFile, status, arcname: str, member_type: bytes, target: str = "", *, overridden: bool = False) -> TarInfo:
    """Build the member from the checked descriptor or link status. Resolve owner names once per archive."""
    info = tf.tarinfo()
    info.name = arcname
    info.mode = S_IMODE(status.st_mode)
    info.uid, info.gid, info.mtime = status.st_uid, status.st_gid, status.st_mtime
    if member_type == REGTYPE:
        inode = status.st_ino, status.st_dev
        if status.st_nlink > 1 and not overridden and not tf.dereference and inode[0]:
            first = vars(tf)["inodes"].setdefault(inode, arcname)
            if first != arcname:
                member_type, target = LNKTYPE, first
        if member_type == REGTYPE:
            info.size = status.st_size
    info.type, info.linkname = member_type, target
    users, groups = vars(tf).setdefault("_bw_owners", ({}, {}))
    if pwd is not None:
        if info.uid not in users:
            users[info.uid] = ""
            with suppress(KeyError):
                users[info.uid] = pwd.getpwuid(info.uid)[0]
        info.uname = users[info.uid]
    if grp is not None:
        if info.gid not in groups:
            groups[info.gid] = ""
            with suppress(KeyError):
                groups[info.gid] = grp.getgrgid(info.gid)[0]
        info.gname = groups[info.gid]
    return info


def _open_below(name: str, flags: int, directory: int) -> int | None:
    """Open `name` (one component) relative to `directory` without following a link, or None when it is one, or no longer what it was listed as."""
    try:
        return os_open(name, flags | O_NOFOLLOW | O_CLOEXEC, dir_fd=directory)
    except OSError as exc:
        if exc.errno in (ELOOP, ENOTDIR, ENXIO, EISDIR):
            return None
        raise


# What this code itself leaves beside a cache file, and nothing else: a staged write (`.<name>.<8 characters>.bw-tmp`, from `NamedTemporaryFile(prefix=".<name>.",
# suffix=".bw-tmp")` in `jobs._stage_file` and `cache_restore.write_atomic`) and the backup an older build moved a withdrawn file to (`.<name>.pending-delete`).
# A plugin file called `report.pending-delete` or `x.bw-tmp` has no leading dot and no random part: it is a cache file and is published.
_STAGED_CACHE_NAME = re_compile(r"\.(?P<target>.+)\.[a-z0-9_]{8}\.bw-tmp", DOTALL)
# What `Job.cache_files` stages (`.<name>.set.<8 characters>.bw-tmp`): written only under the cache publication lock, so one met while holding that lock is the
# orphan of a process that died inside a set.
_STAGED_SET_NAME = re_compile(r"\.(?P<target>.+)\.set\.[a-z0-9_]{8}\.bw-tmp", DOTALL)
_BACKUP_CACHE_NAME = re_compile(r"\.(?P<target>.+)\.pending-delete", DOTALL)


def is_internal_cache_name(name: str) -> bool:
    """Whether `name` (a base name) is a temporary of this code's own writers, which must never be copied out of the cache for an instance."""
    return _STAGED_CACHE_NAME.fullmatch(name) is not None or _BACKUP_CACHE_NAME.fullmatch(name) is not None


def staged_target(name: str) -> str | None:
    """The file a write staged under `name` was for (None when `name` is no staged write of this code)."""
    match = _STAGED_CACHE_NAME.fullmatch(name)
    return match["target"] if match else None


def staged_set_target(name: str) -> str | None:
    """The file `Job.cache_files` staged `name` for (None when `name` is not one of its temporaries)."""
    match = _STAGED_SET_NAME.fullmatch(name)
    return match["target"] if match else None


def backup_target(name: str) -> str | None:
    """The file an older build moved aside as `name` when it withdrew it (None when `name` is not such a backup)."""
    match = _BACKUP_CACHE_NAME.fullmatch(name)
    return match["target"] if match else None


def cache_copy_ignore(_directory, names) -> list[str]:
    """`shutil.copytree(ignore=...)` for a copy of the cache: leaves out the internal temporaries. A directory is never one (a name of the convention that is a
    directory is a plugin's directory and is copied)."""
    return [name for name in names if is_internal_cache_name(name) and not Path(_directory, name).is_dir()]


def _scan_directory(descriptor: int, prefix: str, refuse, carry_fifo: bool, skip=None) -> list:
    """What the walk may archive below the open directory, as `(name, type, detail)` in the order `TarFile.add` lists it: `dir` (detail: its own list), `link`
    (its target), `file`, `fifo`. Each entry is looked at with `lstat` relative to its parent descriptor and a directory is opened with `O_NOFOLLOW`; nothing else
    is opened. A socket, a device, a FIFO where none may be, and a name that is no longer what it was listed as are refused with `refuse(relative)`.
    A regular file `skip(name)` is true for is left out, silently: it is neither archived nor copied nor counted.
    """
    entries = []
    for name in sorted(os.listdir(descriptor)):
        relative = prefix + name
        status = os.stat(name, dir_fd=descriptor, follow_symlinks=False)
        if skip is not None and S_ISREG(status.st_mode) and skip(name):
            continue
        if S_ISDIR(status.st_mode):
            below = _open_below(name, O_RDONLY | O_DIRECTORY, descriptor)
            if below is None:
                refuse(relative)
                continue
            try:
                entries.append((name, "dir", _scan_directory(below, relative + "/", refuse, carry_fifo, skip)))
            finally:
                os_close(below)
        elif S_ISLNK(status.st_mode):
            try:
                entries.append((name, "link", os.readlink(name, dir_fd=descriptor)))
            except OSError as exc:
                if exc.errno != EINVAL:
                    raise
                refuse(relative)  # it stopped being a link after it was listed
        elif S_ISREG(status.st_mode):
            entries.append((name, "file", None))
        elif S_ISFIFO(status.st_mode) and carry_fifo:
            entries.append((name, "fifo", None))
        else:
            refuse(relative)
    return entries


def _refused_links(entries: list) -> list[str]:
    """The links of the scan that do not stay inside the kind, in walk order. A link that is refused is a member of the model for the others: whoever follows it
    meets the same failure, so one pass over the whole scan is the decision on the members finally archived."""
    model = {}

    def collect(below: list, prefix: str) -> None:
        for name, kind, detail in below:
            model[prefix + name] = (kind, detail if kind == "link" else None)
            if kind == "dir":
                collect(detail, prefix + name + "/")

    collect(entries, "")
    return [relative for relative, (kind, target) in model.items() if kind == "link" and not _link_stays_inside(model, relative, target)]


def _link_paths(entries: list, prefix: str) -> list[str]:
    paths = []
    for name, kind, detail in entries:
        if kind == "link":
            paths.append(prefix + name)
        elif kind == "dir":
            paths += _link_paths(detail, prefix + name + "/")
    return paths


def _without(entries: list, prefix: str, dropped: set) -> list:
    return [
        (name, kind, _without(detail, prefix + name + "/", dropped) if kind == "dir" else detail)
        for name, kind, detail in entries
        if prefix + name not in dropped
    ]


def _add_directory(tf: TarFile, descriptor: int, arcname: str, prefix: str, entries: list, refuse, overrides: dict) -> None:
    """Add the open directory and the entries the scan kept below it, in the order and with the members `TarFile.add` builds for the same tree.

    Every entry is looked at again, relative to its parent descriptor, and must still be what the scan recorded (a link, with the very same target): an entry
    that changed is refused, never archived, so the members written are among the ones the links were judged against. A directory is walked through its own
    descriptor, a regular file is read from the descriptor it was opened as, a link is recorded as a link and never opened, a FIFO is recorded as the FIFO member
    it always was (named, never opened).
    """
    tf.addfile(_tar_info_of_entry(tf, fstat(descriptor), arcname, DIRTYPE))
    for name, kind, detail in entries:
        child, relative = f"{arcname}/{name}", prefix + name
        try:
            status = os.stat(name, dir_fd=descriptor, follow_symlinks=False)
        except FileNotFoundError:
            refuse(relative)
            continue
        if kind == "dir" and S_ISDIR(status.st_mode):
            below = _open_below(name, O_RDONLY | O_DIRECTORY, descriptor)
            if below is None:
                refuse(relative)
                continue
            try:
                _add_directory(tf, below, child, relative + "/", detail, refuse, overrides)
            finally:
                os_close(below)
        elif kind == "link" and S_ISLNK(status.st_mode):
            try:
                target = os.readlink(name, dir_fd=descriptor)
            except OSError as exc:
                if exc.errno != EINVAL:
                    raise
                target = None  # it stopped being a link after it was looked at
            if target == detail:
                tf.addfile(_tar_info_of_entry(tf, status, child, SYMTYPE, target))
            else:
                refuse(relative)
        elif kind == "file" and S_ISREG(status.st_mode):
            _add_file(tf, descriptor, name, child, relative, refuse, overrides)
        elif kind == "fifo" and S_ISFIFO(status.st_mode):
            tf.addfile(_tar_info_of_entry(tf, status, child, FIFOTYPE))
        else:
            refuse(relative)


def _own_regular(opened: int):
    """The descriptor `opened` as a binary reader when it is a regular file; None when it is not (swapped for a directory, a FIFO or a device since the listing).

    The descriptor is ours from the moment it was opened: whatever is not a returned reader (a rejection, `fstat` or `fdopen` raising) closes it here.
    """
    handle = None
    try:
        if S_ISREG(fstat(opened).st_mode):
            handle = fdopen(opened, "rb")
    finally:
        if handle is None:
            os_close(opened)
    return handle


class _Hashing:
    """The reader `TarFile.addfile` copies a member from, hashing the bytes that go into the archive."""

    def __init__(self, handle):
        self._handle = handle
        self.digest = sha256()

    def read(self, size: int = -1) -> bytes:
        chunk = self._handle.read(size)
        self.digest.update(chunk)
        return chunk


def _add_file(tf: TarFile, directory: int, name: str, arcname: str, relative: str, refuse, overrides: dict) -> None:
    hashes = getattr(tf, "content_hashes", None)  # set by `PinnedDirectory.archive` for the length of its walk; a bare walk records nothing
    opened = _open_below(name, O_RDONLY | O_NONBLOCK, directory)
    if opened is None:
        refuse(relative)
        return
    handle = _own_regular(opened)
    if handle is None:
        refuse(relative)
        return
    with handle:
        status = fstat(opened)
        info = _tar_info_of_entry(tf, status, arcname, REGTYPE, overridden=relative in overrides)
        if relative in overrides:
            # The member that carries this instance's own token: always a regular file with its own bytes, and never the target of a hard link member for a later name.
            data = overrides[relative]
            info.size = len(data)
            if hashes is not None:
                hashes[info.name] = sha256(data).hexdigest()
            tf.addfile(info, BytesIO(data))
        elif info.isreg():
            reader = _Hashing(handle)
            tf.addfile(info, reader)
            if hashes is not None:
                hashes[info.name] = reader.digest.hexdigest()
        else:  # a second name of an inode already in the archive: a hard link member, as `TarFile.add` writes it
            tf.addfile(info)


def _sent_digest(members: list, hashes: dict) -> dict:
    """What an archive carried, per member, as `name -> (type, mode[, size, sha256 | link target])`: no content is kept.

    A hard link member (a second name of an inode already in the archive) is the regular file it names, so that it compares equal to a copy that holds the same
    bytes under its own name.
    """
    digest = {}
    for member in members:
        mode = S_IMODE(member.mode)
        if member.isdir():
            digest[member.name] = ("dir", mode)
        elif member.issym():
            digest[member.name] = ("link", mode, member.linkname)
        elif member.isfifo():
            digest[member.name] = ("fifo", mode)
        elif member.islnk():
            digest[member.name] = digest.get(member.linkname, ("hard link to a member that is not in the archive", member.linkname))
        else:
            digest[member.name] = ("file", mode, member.size, hashes.get(member.name))
    return digest


class CaptureHoldsLinks(OSError):
    """A directory holds links that leave it or entries that are not regular files, so it is not sent or kept. `names`: the members refused, relative to the directory (at most five)."""

    names: tuple = ()


class CaptureChanged(OSError):
    """A directory is no longer what was sent from it: what was copied for the recovery state is not what the instances received, so none of it is kept."""


def _changed(path: Path) -> OSError:
    return OSError(EINVAL, f"{path} changed while it was copied, so it is not kept")


def _copy_attributes(path: Path, status) -> None:
    os.chmod(path, S_IMODE(status.st_mode))
    os.utime(path, ns=(status.st_atime_ns, status.st_mtime_ns))


COPY_CHUNK = 1 << 20


def _read_through(handle, sink=None) -> str:
    """The SHA-256 of what is left of `handle`, written to `sink` as it is read; one chunk in memory at a time."""
    digest = sha256()
    while chunk := handle.read(COPY_CHUNK):
        digest.update(chunk)
        if sink is not None:
            sink.write(chunk)
    return digest.hexdigest()


def _copy_file(descriptor: int, name: str, target: Path, data: bytes | None = None) -> tuple:
    """One regular file of an open directory into `target`, as `(mode, size, sha256)` of what `target` holds.

    The file is opened first and `target` is a new file of its own (`open(..., "xb")`: its own inode, never a hard link to the captured one) written from that open
    descriptor, and the digest is computed over the bytes as they are written: whatever is done to the capture after the copy cannot change `target`, and what
    `target` holds is what was hashed. `data`, when given, is the content to keep in its place (the instance's own settings): a new file with those bytes.
    """
    opened = _open_below(name, O_RDONLY | O_NONBLOCK, descriptor)
    if opened is None:
        raise _changed(target)
    handle = _own_regular(opened)
    if handle is None:
        raise _changed(target)
    with handle:
        status = fstat(opened)
        if data is not None:
            with target.open("xb") as copy:
                copy.write(data)
            _copy_attributes(target, status)
            return S_IMODE(status.st_mode), len(data), sha256(data).hexdigest()
        with target.open("xb") as copy:
            digest = _read_through(handle, copy)
            size = copy.tell()
        _copy_attributes(target, status)
        return S_IMODE(status.st_mode), size, digest


def _copy_directory(descriptor: int, entries: list, destination: Path, prefix: str, overrides: dict, found: dict) -> None:
    """Write what the scan listed below the open directory into `destination`, looking each entry up again relative to its parent descriptor: an entry that is no
    longer what the scan recorded (a link with the very same target, a directory, a regular file, a FIFO) is not kept. What was kept is noted in `found` as
    `_sent_digest` notes what an archive carried."""
    for name, kind, detail in entries:
        target = destination.joinpath(name)
        relative = prefix + name
        try:
            status = os.stat(name, dir_fd=descriptor, follow_symlinks=False)
        except FileNotFoundError:
            raise _changed(target) from None
        if kind == "dir" and S_ISDIR(status.st_mode):
            below = _open_below(name, O_RDONLY | O_DIRECTORY, descriptor)
            if below is None:
                raise _changed(target)
            try:
                target.mkdir(mode=0o700)
                _copy_directory(below, detail, target, relative + "/", overrides, found)
                opened = fstat(below)
                _copy_attributes(target, opened)
                found[f"./{relative}"] = ("dir", S_IMODE(opened.st_mode))
            finally:
                os_close(below)
        elif kind == "link" and S_ISLNK(status.st_mode) and os.readlink(name, dir_fd=descriptor) == detail:
            os.symlink(detail, target)
            found[f"./{relative}"] = ("link", S_IMODE(status.st_mode), detail)
        elif kind == "file" and S_ISREG(status.st_mode):
            mode, size, digest = _copy_file(descriptor, name, target, overrides.get(relative))
            found[f"./{relative}"] = ("file", mode, size, digest)
        elif kind == "fifo" and S_ISFIFO(status.st_mode):
            os.mkfifo(target, S_IMODE(status.st_mode))
            os.chmod(target, S_IMODE(status.st_mode))  # `mkfifo` is cut by the umask
            found[f"./{relative}"] = ("fifo", S_IMODE(status.st_mode))
        else:
            raise _changed(target)


class _RenderStream(BufferedIOBase):
    """A single gzip stream whose compressor can be copied before the instance-specific last member."""

    def __init__(self, output):
        self.output = output
        self.encoder = compressobj(3, wbits=31)
        self.offset = 0

    def write(self, data):
        self.output.write(self.encoder.compress(data))
        self.offset += len(data)
        return len(data)

    def tell(self):
        return self.offset


class PinnedDirectory(os.PathLike):
    """A directory of a state that was opened (and checked) once: what is read from it is below that open directory, whatever its path names now.

    Acts as the path it was opened from where a caller only names it (`str`, `as_posix`, `Path(...)`, the log line of a push), and carries `archive`, which
    `ApiCaller.send_files(archive=...)` uses in place of resolving a path. Borrowed from its `StateTree`, which owns and closes the descriptor.
    """

    def __init__(self, tree: "StateTree", descriptor: int, path: Path, kind: str | None, overrides: dict | None = None):
        self._tree = tree
        self._descriptor = descriptor
        self.path = path
        self.kind = kind
        self.overrides = overrides or {}

    @property
    def _skip(self):
        """What the cache kind leaves out of an archive and of a copy: the internal temporaries, also those a recovery state captured by an earlier build holds."""
        return is_internal_cache_name if self.kind == "cache" else None

    @property
    def fd(self) -> int:
        if self._tree.closed:
            raise ValueError(f"the recovery state {self.path} is closed")
        return self._descriptor

    def __fspath__(self) -> str:
        return self.path.as_posix()

    def __str__(self) -> str:
        return self.path.as_posix()

    def __repr__(self) -> str:
        return f"PinnedDirectory({self.path.as_posix()!r})"

    def as_posix(self) -> str:
        return self.path.as_posix()

    @property
    def name(self) -> str:
        return self.path.name

    def exists(self) -> bool:
        return not self._tree.closed

    def with_override(self, name: str, data: bytes) -> "PinnedDirectory":
        """The same directory, with the regular file `name` (at its top level) archived with `data` in place of its own bytes."""
        return PinnedDirectory(self._tree, self._descriptor, self.path, self.kind, self.overrides | {name: data})

    def override(self, name: str, data: bytes) -> None:
        """Make `data` the content of the regular file `name` (at its top level) of this directory, in every archive and every copy that is made of it from now on.

        The file in the directory is not written: it stays what it was, and the one the archive carries and the copy keeps holds `data`.
        """
        self.overrides[name] = data

    def read_file(self, name: str) -> bytes:
        """The bytes of a regular file directly below this directory, never through a link. Raises `OSError`."""
        with fdopen(open_regular_read(name, dir_fd=self.fd), "rb") as handle:
            return handle.read()

    def has_regular_file(self, name: str) -> bool:
        try:
            os_close(open_regular_read(name, dir_fd=self.fd))
        except OSError:
            return False
        return True

    def archive(self, tf: TarFile, *, common=False):
        """Add this directory to `tf` as `tf.add(realpath(path), arcname=".")` would, walking the descriptors and refusing what it must not follow.

        The configuration (`nginx`) is all or nothing: it is the one tree that cannot be put back in part, and `copytree` refused a special file in it before this
        walk existed, so anything refused there raises `OSError` and nothing is sent. Any other kind goes without what was refused, and the caller reports the
        restore as incomplete (`StateTree.refused`).

        The tree is scanned first and every link is judged on the scan (`_link_stays_inside`); only then are the members written, each one checked again against the
        scan. An override asked for (`with_override`) that is not in the archive exactly once as a regular file fails the archive, as does any change to a link the
        scan kept: both raise `OSError` before anything is sent.
        """
        met = []
        hashes: dict[str, str] = {}
        first = len(tf.getmembers())

        def refuse(relative: str) -> None:
            entry = f"{self.kind}/{relative}" if self.kind else relative
            met.append(entry)
            if entry not in self._tree.refused:
                self._tree.refused.append(entry)

        configuration = self.kind == "nginx"
        entries = _scan_directory(self.fd, "", refuse, carry_fifo=not configuration, skip=self._skip)
        dropped = _refused_links(entries)
        for relative in dropped:
            refuse(relative)
        kept = _without(entries, "", set(dropped))
        if common:
            if self.overrides.keys() != {"variables.env"} or ("variables.env", "file", None) not in kept:
                raise OSError(EINVAL, f"{self.path} has no regular variables.env to carry the instance's own settings")
            kept.remove(("variables.env", "file", None))
        vars(tf)["content_hashes"] = hashes
        try:
            _add_directory(tf, self.fd, ".", "", kept, refuse, self.overrides)
        finally:
            del vars(tf)["content_hashes"]
        members = tf.getmembers()[first:]
        # A link was judged against the other members of the scan (through the link it follows and the directories it crosses). One of them that is not what the
        # scan saw by the time it is written takes the ground from the links already archived through it, and they cannot be taken back: nothing is sent.
        if {f"./{relative}" for relative in _link_paths(kept, "")} != {m.name for m in tf.getmembers() if m.issym()}:
            raise OSError(EINVAL, f"{self.path} changed while it was read, so it is not sent")
        if met and configuration:
            names = ", ".join(_printable(name) for name in met[:5])
            refusal = CaptureHoldsLinks(EINVAL, f"{self.path} holds links that leave it or entries that are not regular files, so it is not sent: {names}")
            refusal.names = tuple(met[:5])
            raise refusal
        # Every override asked for is in the archive exactly once, as a regular file of its own length: an entry that vanished, or became a link or a directory, after
        # the caller read it would otherwise leave the archive without the instance's own credentials and with nothing refused.
        if common:
            return _sent_digest(members, hashes)
        missing = [name for name in self.overrides if sum(m.name == f"./{name}" and m.isreg() for m in tf.getmembers()) != 1]
        if missing:
            raise OSError(
                EINVAL,
                f"{self.path} has no regular file {', '.join(_printable(name) for name in missing)} to carry the instance's own settings, so it is not sent",
            )
        self._tree.record(self.path, _sent_digest(members, hashes))

    def pack_render(self, output: BytesIO) -> None:
        """Compress the checked shared members once. Finish a separate tar.gz and record its full digest for each host."""
        stream = _RenderStream(output)
        prefix = self._tree.render_prefix
        if prefix is not None:
            data, stream.offset, encoder, shared = prefix
            output.write(data)
            stream.encoder = encoder.copy()
        with tar_open(mode="w:", fileobj=stream) as tf:
            if prefix is None:
                shared = self.archive(tf, common=True)
                self._tree.render_prefix = (output.getvalue(), stream.tell(), stream.encoder.copy(), shared)
            start = len(tf.getmembers())
            hashes: dict[str, str] = {}
            vars(tf)["content_hashes"] = hashes
            refused: list[str] = []
            _add_file(tf, self.fd, "variables.env", "./variables.env", "variables.env", refused.append, self.overrides)
            tail = tf.getmembers()[start:]
            if refused or len(tail) != 1 or not tail[0].isreg() or tail[0].name != "./variables.env":
                raise OSError(EINVAL, f"{self.path} has no regular variables.env to carry the instance's own settings")
            sent = shared | _sent_digest(tail, hashes)
        output.write(stream.encoder.flush())
        self._tree.record(self.path, sent)

    def copy_to(self, destination: Path) -> None:
        """Make `destination` (a path that does not exist yet) a copy of this directory as it was opened, as `copytree(symlinks=True)` would.

        What a state keeps of a capture is the content that was sent from it: this reads the open descriptors, never the path the capture had. A regular file is a new
        file of its own (its own inode, written from the open descriptor: never a hard link to the capture, so nothing done to the capture afterwards reaches the copy),
        a link is recreated as the link it is and a FIFO as a FIFO. What the
        archive refuses (a link that leaves the directory, a socket, a device, a FIFO in the configuration) is refused here too, and nothing is kept: `OSError`, with
        `destination` possibly part written, for the caller to remove. `ValueError` when the tree is closed.

        When the directory was archived before (`archive`, which notes what it carried), what is copied here is compared with it member by member (name, type, mode, size,
        link target, and the SHA-256 of the bytes of a regular file, each read once, as it is copied): a member added, removed or replaced since, or one whose bytes or mode
        are not the ones that were sent, raises `CaptureChanged` and nothing is kept. A directory that was never archived is copied as it is.
        """
        met = []
        entries = _scan_directory(self.fd, "", met.append, carry_fifo=self.kind != "nginx", skip=self._skip)
        met += _refused_links(entries)
        if met:
            members = tuple(f"{self.kind}/{name}" if self.kind else name for name in met[:5])
            shown = ", ".join(_printable(name) for name in members)
            refusal = CaptureHoldsLinks(EINVAL, f"{self.path} holds links that leave it or entries that are not regular files, so it is not kept: {shown}")
            refusal.names = members
            raise refusal
        status = fstat(self.fd)
        destination.mkdir(mode=0o700)
        found = {".": ("dir", S_IMODE(status.st_mode))}
        _copy_directory(self.fd, entries, destination, "", self.overrides, found)
        _copy_attributes(destination, status)
        missing = [name for name in self.overrides if found.get(f"./{name}", ("",))[0] != "file"]
        if missing:
            raise OSError(
                EINVAL,
                f"{self.path} has no regular file {', '.join(_printable(name) for name in missing)} to carry the instance's own settings, so it is not kept",
            )
        sent = self._tree.sent.get(self.path.as_posix(), found)
        if sent != found:
            raise CaptureChanged(EINVAL, f"{self.path} changed after it was sent, so it is not kept")


def _open_below_trusted_parent(directory: Path, depth: int = 3) -> int | None:
    """Open `directory` (`<root>/instances/<key>`, or `<root>/.capture-<name>-<id>` with `depth=2`) with every name from the state root down opened `O_DIRECTORY | O_NOFOLLOW` relative to its parent.

    Only the directory that holds the root is resolved (the images link `/var/lib/bunkerweb` to `/data/lib`: that indirection is trusted, as in
    `check_state_root`); the root, `instances` and the state itself are never followed. None when any of them is a link, missing, or not a directory.
    """
    parts = directory.parts
    depth = min(depth, len(parts) - (1 if directory.is_absolute() else 0))
    if depth < 1:
        return None
    base = Path(*parts[: len(parts) - depth]) if len(parts) > depth else Path()
    try:
        descriptor = os_open(base.resolve(), O_RDONLY | O_DIRECTORY | O_CLOEXEC)
    except OSError:
        return None
    try:
        for name in parts[len(parts) - depth :]:
            below = os_open(name, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC, dir_fd=descriptor)
            os_close(descriptor)
            descriptor = below
    except OSError:
        os_close(descriptor)
        return None
    return descriptor


class StateTree:
    """The descriptors of one opened state: its directory and, as they are asked for, its kinds. Close it when the last send is over."""

    def __init__(self, descriptor: int, path: Path):
        self.closed = False
        # What the walk refused to send (a link that leaves its kind, a non-regular file), as `<kind>/<path below it>`, in the order met.
        self.refused: list[str] = []
        # What each directory of this tree carried the last time it was archived (`PinnedDirectory.archive`), by path: digests, never content. `None` is a directory
        # archived twice with different content, which is two different things sent: no copy of it can be both.
        self.sent: dict[str, dict | None] = {}
        self.shared_render = False
        self.render_prefix: tuple | None = None
        self._kinds: dict[str, PinnedDirectory] = {}
        self.directory = PinnedDirectory(self, descriptor, path, None)

    @classmethod
    def open(cls, directory: Path) -> "StateTree | None":
        descriptor = _open_below_trusted_parent(directory)
        return None if descriptor is None else cls(descriptor, directory)

    @classmethod
    def open_capture(cls, directory: Path) -> "StateTree | None":
        """Open a capture (`<root>/.capture-<name>-<id>`) the way a state is opened: the state root and the capture are opened `O_DIRECTORY | O_NOFOLLOW` below the
        trusted parent of the root. None when either is a link, missing, or not a directory. What is read from it afterwards is what it held when it was opened.
        """
        descriptor = _open_below_trusted_parent(directory, 2)
        return None if descriptor is None else cls(descriptor, directory)

    def record(self, path: Path, digest: dict) -> None:
        """Note what an archive of the directory at `path` carried (`_sent_digest`)."""
        key = Path(path).as_posix()
        known = self.sent.get(key, digest)
        self.sent[key] = digest if known == digest else None

    def pin_render(self, rendered: Path, instance_keys) -> None:
        """The job owns the completed private render until promotion. Give each host its own override and digest on that same open tree."""
        self.shared_render = len(instance_keys) > 1
        descriptor = os_open(rendered, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC)
        try:
            status = fstat(descriptor)
            if status.st_uid != os.geteuid() or S_IMODE(status.st_mode) != 0o700:
                raise OSError(EINVAL, f"{rendered} is not a private render directory")
            for name in instance_keys:
                key = f"nginx/{name}"
                if key in self._kinds:
                    raise OSError(EINVAL, f"duplicate configuration in capture: {key}")
                self._kinds[key] = PinnedDirectory(self, os.dup(descriptor), self.directory.path / key, "nginx")
        finally:
            os_close(descriptor)

    def below(self, *names: str, kind: str | None = None, new: bool = True) -> "PinnedDirectory | None":
        """The directory `names` below this tree, every name opened without following a link and relative to the one before; the same object every time it is asked for.

        `kind` is what the archive and the copy treat it as (`nginx` is all or nothing). None when a name is a link, a file or missing. With `new=False` only a directory
        that was opened before is answered: what appeared after the tree was opened is not part of it.
        """
        key = "/".join(names)
        if key not in self._kinds:
            if self.closed or not new:
                return None
            descriptor = None
            try:
                parent = self.directory.fd
                for name in names:
                    child = _open_below(name, O_RDONLY | O_DIRECTORY, parent)
                    if descriptor is not None:
                        os_close(descriptor)
                    descriptor = child
                    if child is None:
                        return None
                    parent = child
            except OSError:
                if descriptor is not None:
                    os_close(descriptor)
                return None
            self._kinds[key] = PinnedDirectory(self, descriptor, self.directory.path.joinpath(*names), kind)
        return self._kinds[key]

    def kind(self, kind: str) -> PinnedDirectory | None:
        """The kind directory of this state as it is now, opened without following a link; None when it is a link, a file, or missing."""
        if kind not in STATE_KINDS:
            return None
        if kind not in self._kinds:
            if self.closed:
                return None
            try:
                descriptor = _open_below(kind, O_RDONLY | O_DIRECTORY, self.directory.fd)
            except OSError:  # missing, or not readable
                return None
            if descriptor is None:
                return None
            self._kinds[kind] = PinnedDirectory(self, descriptor, self.directory.path.joinpath(kind), kind)
        return self._kinds[kind]

    def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        self.render_prefix = None
        for pinned in (*self._kinds.values(), self.directory):
            with suppress(OSError):
                os_close(pinned._descriptor)

    def __del__(self):
        self.close()


class StateManifest(dict):
    """A manifest read through the opened directory of its state. It carries that `StateTree`: asked of this manifest, `kind_directory`, `has_configuration` and
    `unlisted_entries` answer from the opened descriptors instead of from paths. The holder closes `tree`."""

    def __init__(self, manifest: dict, tree: StateTree):
        super().__init__(manifest)
        self.tree = tree


# The captures of this process that are open (`open_capture_tree`), by path: a writer opens its capture once its copies are done, every send reads the descriptors it
# opened, and the promotion that follows reads the same ones. Closed by the promotion, or by the writer when its run ends.
_OPEN_CAPTURES: dict[str, StateTree] = {}


def open_capture_tree(capture: Path) -> StateTree | None:
    """Open `capture` once (`StateTree.open_capture`) and keep it for `capture_tree` until `close_capture_tree`; one already open for that path is closed first."""
    close_capture_tree(capture)
    tree = StateTree.open_capture(capture)
    if tree is not None:
        _OPEN_CAPTURES[Path(capture).as_posix()] = tree
    return tree


def capture_tree(path: Path) -> StateTree | None:
    """The open tree of the capture that `path` is, or is below (None when none is open): what a send or a promotion of a part of a capture reads through."""
    for candidate in (path, *Path(path).parents):
        tree = _OPEN_CAPTURES.get(Path(candidate).as_posix())
        if tree is not None:
            return tree
    return None


def close_capture_tree(capture: Path) -> None:
    tree = _OPEN_CAPTURES.pop(Path(capture).as_posix(), None)
    if tree is not None:
        tree.close()


def archive_kwargs(source) -> dict:
    """The keyword a push passes to `send_files` for a source that was opened and checked once (`{}` for a plain path: the call is then what it always was)."""
    if not isinstance(source, PinnedDirectory):
        return {}
    if source.kind == "nginx" and source._tree.shared_render and source.overrides.keys() == {"variables.env"}:
        return {"packed": source.pack_render}
    return {"archive": source.archive}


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
        # The capture opened once its writer is done copying (`pinned`): from then on what is sent and promoted is read through it.
        self.tree: StateTree | None = None

    def pinned(self, *names: str, kind: str | None = None) -> "PinnedDirectory | None":
        """The directory `names` of this capture, opened without following a link (`StateTree.below`); the capture itself is opened by the first call.

        Called when the copy into it is complete: a swap of the capture or of anything below it after this point changes nothing that is read through the result.
        None when the capture or a name below it is a link, missing, or not a directory. Closed by `release`.
        """
        if self.tree is None:
            self.tree = StateTree.open_capture(self.path)
        return None if self.tree is None else self.tree.below(*names, kind=kind)

    def release(self) -> None:
        """Remove the directory and let go of its lock. Safe to call twice."""
        if self.tree is not None:
            self.tree.close()
            self.tree = None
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


def registered_names(root: Path, host: str, uncertain: list | None = None) -> list[str]:
    """The hostnames a destination called `host` is filed under: `host` itself, and every hostname with a record in `root` that differs from it only by case.

    `host_of(api)` is lower case (`urlsplit`), the key of a state is the hostname as the database gave it (`instance_key` folds nothing): a fallback destination `bw-1` has to find the record of
    the registered `BW-1`, or it is never armed. Only records are looked at, and only a case-insensitive equality counts (`bw-10` is another host). A root that cannot be listed: `[host]`.
    A listing that FAILED (anything but an observed absence of the directory, `_ABSENT_ERRNOS`; a state root behind a link too) proves nothing about the records: the failure is appended to
    `uncertain` when the caller passes it, and the caller treats the host as one it could not arm.
    """
    names = [host]
    wanted = host.strip("[]").lower()
    try:
        check_state_root(root)
        entries = os.listdir(root.joinpath("instances"))
    except StateRootError as exc:
        if uncertain is not None:
            uncertain.append(exc)
        return names
    except OSError as exc:
        if uncertain is not None and exc.errno not in _ABSENT_ERRNOS:
            uncertain.append(exc)
        return names
    for entry in sorted(entries):
        if entry.endswith(RECORD_SUFFIX):
            name = unquote(key_of_entry(entry))
            if name not in names and name.strip("[]").lower() == wanted:
                names.append(name)
    return names


def set_path(root: Path, instance) -> Path:
    return root.joinpath("instances", instance_key(instance.get("hostname", "unknown")))


def ensure_state_root(root: Path) -> None:
    """The directory every piece of recovery material lives under: owner only, before anything is written into it. Never through a link."""
    check_state_root(root)
    root.parent.mkdir(parents=True, exist_ok=True)
    for directory in (root, root.joinpath("instances")):
        directory.mkdir(mode=0o700, exist_ok=True)
        directory.chmod(0o700)


# What a failed read of a manifest says about the state: these errnos are an OBSERVED absence (no such file or directory, a link, a file that is not a regular one); any other
# failure (`EIO`, `EMFILE`, `EACCES`...) says nothing about what the state holds.
_ABSENT_ERRNOS = frozenset({ENOENT, ENOTDIR, ELOOP, EINVAL})


def read_manifest_checked(directory: Path) -> tuple[dict | None, OSError | None]:
    """`(manifest, failure)`: the manifest of a state as `read_manifest` gives it, and the `OSError` when the read FAILED for a reason that proves nothing.

    `failure` is the exception when the read raised an `OSError` that is not an observed absence (`_ABSENT_ERRNOS`): the state may well be there and valid. A missing file, a link or a
    non-regular file, content that is not JSON or not an object, is observed: the manifest is None and `failure` is None.
    """
    try:
        if isinstance(directory, PinnedDirectory):
            descriptor = open_regular_read(SET_MANIFEST, dir_fd=directory.fd)
        else:
            descriptor = open_regular_read(directory.joinpath(SET_MANIFEST))
        with fdopen(descriptor, encoding="utf-8") as handle:
            manifest = loads(handle.read())
    except ValueError:
        return None, None
    except OSError as exc:
        return None, (None if exc.errno in _ABSENT_ERRNOS else exc)
    return (manifest if isinstance(manifest, dict) else None), None


def read_manifest(directory: Path) -> dict | None:
    """The manifest of a state, or None when it is missing, unreadable, not an object, or not a regular file (a link or a FIFO is no manifest).

    `directory` is a path, or a `PinnedDirectory` (the opened state): then the manifest is read from that open directory, whatever its path names by now.
    """
    return read_manifest_checked(directory)[0]


def _read(directory, uncertain: list | None) -> dict | None:
    """The manifest of `directory` (`read_manifest`). A caller that must tell an observed absence from a read that FAILED passes `uncertain`: the failure of THIS read is appended to it, never a second look's."""
    if uncertain is None:
        return read_manifest(directory)
    manifest, failure = read_manifest_checked(directory)
    if failure is not None:
        uncertain.append(failure)
    return manifest


# ── the eligibility record ─────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
#
# A recovery state is eligible for a put-back only through a record, `<key>.gen` beside it, written atomically (an exclusive temporary beside it, `fsync`, rename):
#
#     {"generation": "<token>"}                      plain: the state whose manifest names that generation may be put back, by anyone
#     {"generation": "<token>", "owner": "<token>"}  pending: a publication is in progress; only that publication may put that generation back
#
# Every manifest carries the `generation` of the state it describes (a random token made when the state is built). A reader selects a state only when the record exists, can be
# read, and names the generation of the manifest the reader itself read; a pending record counts only for the run that owns it. No record, a record that cannot be read, another
# generation, or a pending record of another run: no state for that host. So a state that was put back by a rename, a replacement of the directory, a superseded `<key>.old`, or
# anything written before records existed, is never eligible by itself.
#
# A publication sets the record of every host it will send to PENDING before anything is sent (`begin_publication`), returns it to plain after a put-back that the instance
# confirmed (`restore_eligible`), and writes the record of the new generation as the very last step of an install (`install_set`). A run that dies in between leaves the record
# pending, and the host has no recovery copy until the next successful push.


class Record(NamedTuple):
    """What `<key>.gen` says: the generation that may be put back and, while a publication is in progress, the token of the run that owns it."""

    generation: str
    owner: str | None = None


class Owner(str):
    """The token of one publication (a run of `push-configs`, a cache round). A `str`, so it compares with the owner a record holds; `unarmed` collects the hosts that could not be set pending."""

    def __new__(cls, value: str | None = None):
        instance = super().__new__(cls, value or uuid4().hex)
        instance.unarmed = []  # hosts whose record could not be set pending (or not durably)
        instance.settled = set()  # hosts that a promotion, a late arming, a withdrawal or a Rule A release has since settled
        instance.unenumerated = (
            set()
        )  # destinations whose records could not be LISTED: the status of the one record found says nothing of the names never inspected (`note_unenumerated`)
        instance.kept_causes = (
            {}
        )  # hostname -> why its recovery copy could not be kept, as the full push noted it: the final notice of the run merges the unsettled hosts into these
        return instance


def new_generation() -> str:
    return uuid4().hex


def _record_beside(directory: Path) -> Path:
    """The record of the state at `directory` (`<root>/instances/<key>`)."""
    return directory.with_name(directory.name + RECORD_SUFFIX)


def record_path(root: Path, instance) -> Path:
    return _record_beside(set_path(root, instance))


def read_record_checked(path: Path) -> tuple[Record | None, OSError | None]:
    """`(record, failure)`: the record at `path`, and the `OSError` when the read FAILED for a reason that proves nothing (as `read_manifest_checked` does for a manifest).

    A missing file, a link, a file that is not a regular one, content that is not a record, are observed: no record, no failure.
    """
    try:
        with fdopen(open_regular_read(path), encoding="utf-8") as handle:
            content = loads(handle.read())
    except ValueError:
        return None, None
    except OSError as exc:
        return None, (None if exc.errno in _ABSENT_ERRNOS else exc)
    generation, owner = content.get("generation") if isinstance(content, dict) else None, content.get("owner") if isinstance(content, dict) else None
    if not isinstance(generation, str) or not generation or not (owner is None or (isinstance(owner, str) and owner)):
        return None, None
    return Record(generation, owner), None


def _write_record(path: Path, generation: str, owner: str | None = None) -> None:
    """Make the record at `path` say `generation` (pending for `owner` when given). Atomic: an exclusive temporary beside it, `fsync`, rename, `fsync` of the directory. Raises `OSError`."""
    temporary = path.with_name(f"{path.name}.{uuid4().hex}.tmp")
    descriptor = open_regular_nofollow(temporary, exclusive=True)
    try:
        with fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(dumps({"generation": generation} if owner is None else {"generation": generation, "owner": str(owner)}))
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    except BaseException:
        with suppress(OSError):
            temporary.unlink()
        raise
    _sync_directory(path.parent)  # the rename is durable once its directory is: a failure is NOT swallowed (the caller says what it means, see each call)


def _sync_directory(directory: Path) -> None:
    """`fsync` of `directory`. Raises `OSError`: a rename or an unlink in it is not durable until this returned, and a filesystem crash may bring the previous entry back.

    What a failure leads to, per caller: `begin_publication` (pending write) -> the host is unarmed (`owner.unarmed`, send with the warning); `install_set` (the record of the new generation)
    -> `NotInService`; `forget_cache_in` -> the rewrite is not in service (False); `restore_eligible` -> False (the record is not returned to plain, the host stays at risk until settled);
    `withdraw` (the record removal) -> False (it may come back after a crash).
    """
    descriptor = os_open(directory, O_RDONLY | O_DIRECTORY | O_CLOEXEC)
    try:
        os.fsync(descriptor)
    finally:
        os_close(descriptor)


def _eligible(record: Record | None, manifest: dict, owner) -> bool:
    """Whether `record` makes the state whose manifest is `manifest` eligible for the run `owner` (None: a reader that owns no publication)."""
    generation = manifest.get("generation")
    if record is None or not isinstance(generation, str) or record.generation != generation:
        return False
    return record.owner is None or (owner is not None and record.owner == owner)


def _selected(directory: Path, manifest: dict, owner, uncertain: list | None) -> bool:
    """Whether the record beside `directory` makes the state with this manifest eligible. A record that could not be READ is reported in `uncertain` and selects nothing."""
    record, failure = read_record_checked(_record_beside(directory))
    if failure is not None and uncertain is not None:
        uncertain.append(failure)
    return _eligible(record, manifest, owner)


def begin_publication(root: Path, instance, owner) -> bool:
    """Set the record of `instance` PENDING for `owner`, before anything is sent to it: the record keeps naming the generation it named (the one that may be put back) and says whose it is.

    Nothing to do, and True, when there is no record (no state is eligible), when it is already pending for this run, or pending for another one (that one is dead: nobody but
    its owner could use that generation, and no run revives it). False when the record could not be written: the host's older copy is still eligible, and `owner.unarmed` names it.
    Needs no lock beyond the publication lock the caller holds: it writes one small file.
    """
    try:
        ensure_state_root(root)
        path = record_path(root, instance)
        record, failure = read_record_checked(path)
        if failure is not None:
            raise failure
        if record is None or record.owner is not None:
            return True
        _write_record(path, record.generation, owner)
    except (OSError, StateRootError):
        if hasattr(owner, "unarmed") and instance.get("hostname") not in owner.unarmed:
            owner.unarmed.append(instance.get("hostname"))
        return False
    _settle(owner, instance)  # armed (again): pending for this run, so nothing older is eligible for anyone else
    return True


def _settle(owner, instance) -> None:
    """Say that the host of `instance` is no longer at risk for the run `owner` (it was armed late, withdrawn, promoted or released on evidence)."""
    if hasattr(owner, "settled"):
        owner.settled.add(instance.get("hostname"))


def note_unenumerated(owner, host: str) -> None:
    """The records `host` may be filed under could not be listed (`registered_names(..., uncertain)`). Kept apart from `owner.unarmed`: arming or settling the ONE record that was found (`bw-1`) says
    nothing of the names never inspected (`BW-1`), so only an enumeration that succeeds for the host (`note_enumerated`) clears this."""
    if hasattr(owner, "unenumerated"):
        owner.unenumerated.add(host)


def note_enumerated(owner, host: str) -> None:
    """The records of `host` were listed without a failure: the enumeration doubt of an earlier round of this run is gone."""
    if hasattr(owner, "unenumerated"):
        owner.unenumerated.discard(host)


def unsettled_hosts(owner) -> list:
    """The hostnames this run could not arm (`owner.unarmed`) and that nothing has settled since, then the destinations whose records could not be listed and have not been since: their older generation
    may still be eligible although the host may run another."""
    if not hasattr(owner, "unarmed"):
        return []
    hosts = [host for host in dict.fromkeys(owner.unarmed) if host not in owner.settled]
    return list(dict.fromkeys([*hosts, *sorted(getattr(owner, "unenumerated", ()))]))


def restore_eligible(root: Path, instance, owner) -> bool:
    """Return the record of `instance` from pending-for-`owner` to plain, naming the same generation: the owner has EVIDENCE of what the host runs (Rule A: nothing was sent to it, or it
    refused the reload for certain and the put-back was made, or the put-back was made and a reload of it was confirmed), so that generation is again the last working one.

    Only a record that is pending for THIS run is turned plain; for a host this run could not arm (`owner.unarmed`, its record is plain and still names that generation) the evidence settles it.
    Anything else is left as it is and the answer is False. A directory `fsync` that fails is a failure: the record is not claimed to be plain.
    """
    try:
        path = record_path(root, instance)
        record, failure = read_record_checked(path)
        if failure is not None or record is None or owner is None:
            return False
        if record.owner is None and instance.get("hostname") in getattr(owner, "unarmed", ()):
            check_state_root(root)  # a state directory behind a link is never vouched for
            _settle(owner, instance)
            return True
        if record.owner != owner:
            return False
        _write_record(path, record.generation)
    except (OSError, StateRootError):
        return False
    _settle(owner, instance)
    return True


def withdraw(root: Path, instance, owner=None) -> bool:
    """Make no state of `instance` eligible: the record goes. For a writer that cannot take the state lock, or whose view of the state cannot be trusted. True when no state is eligible afterwards
    AND that is durable: the record is gone, or it is pending (only its dead owner could use it), and the directory sync that makes the removal (or the write of the pending record) survive a crash
    succeeded. False when the record could not be removed and is still plain, or when what is seen (gone, or pending) is not known to be durable: the host stays unsettled.
    """
    try:
        ensure_state_root(root)
        path = record_path(root, instance)
        path.unlink(missing_ok=True)
        _sync_directory(path.parent)  # an unlink that is not durable may bring the record back after a crash
    except (OSError, StateRootError):
        # The removal did not complete. What is on the disk now settles the host only when it is no state's eligibility (gone, or pending) AND a directory sync succeeds now:
        # a pending record whose write was never synced (a failed arming) may vanish in a crash and leave the plain older one in its place.
        try:
            path = record_path(root, instance)
            record, failure = read_record_checked(path)
            if failure is not None or (record is not None and record.owner is None):
                return False
            _sync_directory(path.parent)
        except (OSError, StateRootError):
            return False
    _settle(owner, instance)
    return True


def pending_hosts(root: Path, instances) -> list[str]:
    """The hostnames of `instances` whose record is pending: they have a recovery copy that no run may put back, until a full push writes a new one. A record that cannot be read says nothing and is left out.

    Only meaningful under `publication_lock`, or as a hint: a publication in progress holds its records pending too.
    """
    check_state_root(root)
    records = ((instance, read_record_checked(record_path(root, instance))[0]) for instance in instances)
    return [str(instance.get("hostname")) for instance, record in records if record is not None and record.owner is not None]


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
    For a manifest that came with its opened state (`open_state(..., pin=True)`) the answer is the `PinnedDirectory` of that kind, opened now without following a link.
    """
    kinds = listed_kinds(manifest)
    if kinds is None or kind not in kinds:
        return None
    tree = getattr(manifest, "tree", None)
    if tree is not None:
        return tree.kind(kind)
    path = directory.joinpath(kind)
    return path if path.is_dir() and not path.is_symlink() else None


def has_configuration(directory: Path, manifest: dict) -> bool:
    """Whether the state holds the instance's own configuration: a listed, real `nginx` directory with a regular `variables.env` (never a link)."""
    nginx = kind_directory(directory, manifest, "nginx")
    if nginx is None:
        return False
    if isinstance(nginx, PinnedDirectory):
        return nginx.has_regular_file("variables.env")
    variables = directory.joinpath("nginx", "variables.env")
    return variables.is_file() and not variables.is_symlink()


def names_instance(manifest: dict, instance) -> bool:
    """Whether the manifest says the state is the one of this very instance (hostname and creation date)."""
    return manifest.get("identity") == instance_identity(instance)


# The one temporary our own code leaves in a state directory: `forget_cache` writes `<manifest>.<uuid4 hex>.tmp` and renames it over the manifest. Every other
# writer works in a `.new` or `.old` directory beside the state, never inside it, so nothing else is expected there besides the kinds and the manifest.
_MANIFEST_TEMPORARY = re_compile(rf"{re_escape(SET_MANIFEST)}\.[0-9a-f]{{32}}\.tmp")


_LOCK_STILL_HELD = re_compile(r" is still held after [0-9.]+ ?s$")
# What a row may carry of a name or a hostname: one line (`_printable`), cut. A name is data (a member of a capture, relative to it), so it is bounded as such.
_ROW_NAME_MAX = 80
_ROW_HOST_MAX = 100
_ROW_NAMES_MAX = 5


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
    tree = getattr(manifest, "tree", None)
    try:
        names = os.listdir(tree.directory.fd) if tree is not None else [entry.name for entry in directory.iterdir()]
        return sorted(name for name in names if not _ours(name) and name not in listed)
    except (OSError, ValueError):
        return []


def unlisted_warning(hostname, entries: list[str]) -> str:
    """The one line a restore logs for the entries of `unlisted_entries` (names only, at most five, no content, escaped so that a name cannot split the line)."""
    names = ", ".join(_printable(name) for name in entries[:5]) + (f" and {len(entries) - 5} more" if len(entries) > 5 else "")
    return f"The recovery copy of {hostname} holds entries its manifest does not list: {names}. They were not sent"


def _cut(text, limit: int) -> str:
    """`text` as one escaped line of at most `limit` characters, cut with `...`."""
    text = _printable(str(text))
    return text if len(text) <= limit else text[: limit - 3] + "..."


def _host_names(hosts: list) -> str:
    """At most five hostnames, each escaped and cut (a hostname cannot split a line or fill one), then `and N more`."""
    shown = ", ".join(_cut(host, _ROW_HOST_MAX) for host in hosts[:_ROW_NAMES_MAX])
    return shown + (f" and {len(hosts) - _ROW_NAMES_MAX} more" if len(hosts) > _ROW_NAMES_MAX else "")


host_names = _host_names  # for the worker, which names hosts in its own row lines
cut_text = _cut  # and cuts a line of its own the same way


def _row_names(names) -> str:
    """The members of a capture a row names: at most five, relative to the capture as the walk gave them, each escaped and cut, then `and N more`."""
    names = list(names)
    shown = ", ".join(_cut(name, _ROW_NAME_MAX) for name in names[:_ROW_NAMES_MAX])
    return shown + (f" and {len(names) - _ROW_NAMES_MAX} more" if len(names) > _ROW_NAMES_MAX else "")


def _errno_name(exc) -> str | None:
    code = exc.errno if isinstance(exc, OSError) else None
    return errorcode.get(code) if isinstance(code, int) else None


def row_cause(exc) -> str:
    """Why something failed, as text a run row may carry: the exception's message is NEVER in it (it can hold an absolute path or any text), only

    - a cause the code recognises (a capture that changed after it was sent, one that held links or entries that are not regular files with their member names relative
      to the capture, a state directory that is a link, a lock that was still held or could not be taken), each a fixed sentence; or
    - for anything else, the exception's type name and, for an `OSError`, its `errno` name: `OSError (ENOENT)`, `KeyError` (`row_kind`).

    For the sites that raise or catch the exception from the worker's own code (a capture copy, a state lock, a round). An exception that came out of a JOB goes
    through `row_kind` instead: a job can raise `CaptureHoldsLinks` itself, and its `names` would then be text of the job's choosing.
    """
    if isinstance(exc, CaptureChanged):
        return "the capture changed after it was sent"
    if isinstance(exc, NotInService):
        return NEW_COPY_NOT_IN_SERVICE
    if isinstance(exc, CaptureHoldsLinks):
        names = _row_names(getattr(exc, "names", ()))
        return "the capture held links that leave it or entries that are not regular files" + (f": {names}" if names else "")
    if isinstance(exc, StateRootError):
        return "the recovery state directory is a symbolic link"
    if isinstance(exc, StateLockError):
        if _LOCK_STILL_HELD.search(str(exc)):
            return "the lock was still held when the wait ran out"
        code = _errno_name(exc.__cause__)
        return "the lock could not be taken" + (f" ({code})" if code else "")
    return row_kind(exc)


def row_kind(exc) -> str:
    """What a run row says of an exception it did not construct itself: its type name and, for an `OSError`, its `errno` name, and nothing else.

    The form for a GENERIC job boundary (the crash row of `execute_job`, the executor's failure row): the exception came out of job code, so nothing it carries is copied
    (not its message, not `CaptureHoldsLinks.names`, which a job can raise itself with any text), and no cause is recognised from it. `row_cause` is for the sites
    that construct the exception themselves.
    """
    kind = "".join(char for char in type(exc).__name__ if char.isalnum() or char == "_")[:60] or "Exception"
    code = _errno_name(exc)
    return f"{kind} ({code})" if code else kind


def keep_failure_cause(exc) -> str:
    """Why a recovery copy could not be kept, in an operator's words, from `row_cause` (never the message of the exception; at most 120 characters, one line)."""
    return _one_line(row_cause(exc), 120)


# The cause that is added to a host's when its older recovery copy could not be invalidated for certain (`forget_cache_in`, `begin_publication`): the older copy is neither gone nor
# marked, so a later refused reload on that host may restore it over what the host runs now. A fixed sentence: no path, no exception text.
OLDER_COPY_UNMARKED = "its older copy could not be marked as out of date"
# The cause of a host whose NEW copy is in place and whole but whose stale marker could not be removed (`NotInService`): not eligible until the next successful push.
NEW_COPY_NOT_IN_SERVICE = "its new copy could not be put in service"
_CAUSE_MAX = 200


def unmarked_cause(cause: str) -> str:
    """`cause` followed by `OLDER_COPY_UNMARKED`, one line of at most 200 characters (the cause is cut, never the sentence); the sentence alone for an empty cause."""
    head = _one_line(cause, _CAUSE_MAX - len(OLDER_COPY_UNMARKED) - 2) if cause else ""
    return f"{head}; {OLDER_COPY_UNMARKED}" if head else OLDER_COPY_UNMARKED


def recovery_copy_notice(hosts: list, cause: str, *, cache: bool = False, names: str | None = None) -> str:
    """The one line of a run that succeeded and could not keep the recovery copy of `hosts`: what was applied, why, and what it means for a refused reload.

    `cache` is the cache round's wording (the copy of the configuration is still there, only the cache in it could not be updated). A `cause` made by `unmarked_cause` says the
    opposite of the usual consequence: the older copy was not invalidated, so a refused reload may put it back. `names` is the host list as the line writes it (default: `_host_names`).
    """
    names = _host_names(hosts) if names is None else names
    unmarked = OLDER_COPY_UNMARKED in cause
    if cache:
        consequence = f"an older cache may be put back on {names}" if unmarked else f"the cache cannot be put back on {names} until the next successful push"
        return f"The cache was applied, but the recovery copy of {names} could not be updated with it ({cause}). If a later reload is refused, {consequence}"
    consequence = f"an older state may be put back on {names}" if unmarked else f"there is nothing to put back on {names} until the next successful push"
    return f"The configuration was applied, but the recovery copy of {names} could not be kept ({cause}). If a later reload is refused, {consequence}"


def _fitted_notice(hosts: list, cause: str, *, cache: bool, limit: int = REFUSAL_MAX_LENGTH) -> str:
    """`recovery_copy_notice` of `hosts` in at most `limit` characters, whole: the hostnames are written twice in it, so when it is too long fewer of them are named (the rest are counted, `and N more`) and, for one that is
    still too long, the name is cut. The summary and the consequence are never cut."""
    line = recovery_copy_notice(hosts, cause, cache=cache)
    if len(line) <= limit:
        return line
    room = max((limit - len(recovery_copy_notice(hosts, cause, cache=cache, names=""))) // 2, 1)
    for count in range(min(len(hosts), _ROW_NAMES_MAX), 0, -1):
        rest = len(hosts) - count
        names = ", ".join(_cut(host, _ROW_HOST_MAX) for host in hosts[:count]) + (f" and {rest} more" if rest else "")
        if len(names) <= room:
            return recovery_copy_notice(hosts, cause, cache=cache, names=names)
    suffix = f" and {len(hosts) - 1} more" if len(hosts) > 1 else ""
    return recovery_copy_notice(hosts, cause, cache=cache, names=_cut(hosts[0], max(room - len(suffix), 4)) + suffix)


def _copy_notices(causes: dict, *, cache: bool) -> str:
    """One line for `causes` (host -> why its copy could not be kept).

    The hosts whose older copy may still be put back (`OLDER_COPY_UNMARKED` in the cause) come FIRST and always whole: their summary and consequence are reserved room, and when they
    are too many to be named the rest are counted. The hosts whose older copy is certainly out of use follow in what is left (cut with `...`; dropped when almost nothing is). A row with
    hosts of one kind only is the one sentence it always was.
    """
    ordinary = {host: cause for host, cause in causes.items() if OLDER_COPY_UNMARKED not in cause}
    at_risk = {host: cause for host, cause in causes.items() if OLDER_COPY_UNMARKED in cause}
    if not at_risk:
        return recovery_copy_notice(list(ordinary), next(iter(ordinary.values())), cache=cache)
    structure = (list(at_risk), next(iter(at_risk.values())), cache)
    head = _fitted_notice(structure[0], structure[1], cache=cache)
    if not ordinary:
        return Notice(head, structure)
    room = REFUSAL_MAX_LENGTH - len(head) - 2
    tail = recovery_copy_notice(list(ordinary), next(iter(ordinary.values())), cache=cache)
    return Notice(f"{head}. {_cut(tail, room)}" if room >= 24 else head, structure)


def fitted_at_risk(notice, limit: int) -> str | None:
    """The at-risk part of `notice` (the hosts whose older copy may still be put back) in at most `limit` characters, formatted again with the existing `and N more` form: the summary and the
    consequence are whole, only the hostnames shrink. `None` for a notice that holds no such structure (a plain line) or that cannot be made to fit (`limit` below its fixed text).
    """
    at_risk = getattr(notice, "at_risk", None)
    if at_risk is None:
        return None
    hosts, cause, cache = at_risk
    line = _fitted_notice(hosts, cause, cache=cache, limit=limit)
    return line if len(line) <= limit else None


def note_unkept_copies(instances: list, causes: dict) -> None:
    """Hand the worker the notice of a run that succeeded but could not keep the recovery copy of `instances` (nothing when the list is empty).

    `causes` maps a hostname to why (`keep_failure_cause`); the first instance's cause is the one said. Job side.
    """
    if not isinstance(instances, list) or not instances:
        return
    per_host = {str(instance.get("hostname", "unknown")): causes.get(instance.get("hostname")) or "the copy could not be built" for instance in instances}
    note_notice(_copy_notices(per_host, cache=False))


def reload_refusal_line(restored: list, failed: list, linked: list = ()) -> str:
    """The one line a full push hands to the worker when its reload failed (`note_refusal`), stored as the reason of the failed run.

    Says what happened and where the instances stand, by hostname. "The new configuration was not kept" is claimed only for the hosts in `restored`, whose last
    accepted files were put back and reloaded; for the hosts in `failed` it says the put-back could not be made and their files may still be the ones just
    pushed (what the push itself logs for them). Nothing is claimed for the fleet. It does not carry what NGINX answered: that text can quote configuration
    lines an operator wrote, and the failover banner (`bw_metadata.failover_message`) already holds it. Names are escaped (a hostname cannot split the line)
    and at most five are listed per group. `linked`: the instances whose recovery copy held links that a restore refused to send.
    """
    names = _host_names
    parts = ["The reload failed on at least one instance."]
    if restored:
        parts.append(f"The last accepted files were put back and reloaded on {names(restored)}, so the new configuration was not kept there.")
    if failed:
        parts.append(
            f"On {names(failed)} the last accepted files could not be put back, or could not be reloaded after the put-back: their files may still be the "
            "ones just pushed."
        )
    if linked:
        parts.append(f"The recovery copy of {names(linked)} held links or entries that are not regular files, which were not sent.")
    return " ".join(parts) + " The change stays pending"


def refused_warning(hostname, entries: list[str]) -> str:
    """The one line a restore logs for what the walk of the opened state refused (`StateTree.refused`): names only, at most five, escaped like `unlisted_warning`."""
    names = ", ".join(_printable(name) for name in entries[:5]) + (f" and {len(entries) - 5} more" if len(entries) > 5 else "")
    return f"The recovery copy of {hostname} holds links that leave their directory or entries that are not regular files: {names}. They were not sent"


def refused_notice(hostname, entries: list[str]) -> str:
    """`refused_warning` for a run row: the same sentence, with the member names bounded (`_row_names`) and the hostname cut."""
    return (
        f"The recovery copy of {_cut(hostname, _ROW_HOST_MAX)} holds links that leave their directory or entries that are not regular files: "
        f"{_row_names(entries)}. They were not sent"
    )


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


def open_state(directory: Path, instance, *, pin: bool = False, owner=None) -> dict | None:
    """The manifest of the state at `directory` when it may be sent to `instance`, read once; None when it may not be.

    What a restore asks before it decides anything about a state it found earlier: the path is a real directory (a link is never followed to another state), its manifest is valid
    (`listed_kinds`), names this instance (`names_instance`, the comparison `confirmed_set` makes) and carries the generation the eligibility record beside the state names (`_eligible`; a
    pending record counts for `owner` only). The caller uses the manifest returned for every decision up to its last send and reads it no more: a second read could be of another
    state. A directory that is not one has no manifest.

    With `pin` the state is opened ONCE for a send (`StateTree.open`) and the manifest is read, and every later question asked of it, through that open directory:
    the result is a `StateManifest` whose `tree` the caller closes after its last send. The generation is compared with the record on the manifest read through that descriptor.
    Without it nothing stays open and the answer is a plain dict.
    """
    if pin:
        tree = StateTree.open(directory)
        if tree is None:
            return None
        try:
            manifest = read_manifest(tree.directory)
            if manifest is None or listed_kinds(manifest) is None or not names_instance(manifest, instance) or not _selected(directory, manifest, owner, None):
                tree.close()
                return None
            return StateManifest(manifest, tree)
        except BaseException:
            tree.close()
            raise
    if directory.is_symlink():
        return None
    manifest = read_manifest(directory)
    if manifest is None or listed_kinds(manifest) is None or not names_instance(manifest, instance) or not _selected(directory, manifest, owner, None):
        return None
    return manifest


def confirmed_set(root: Path, instance, uncertain: list | None = None, owner=None) -> Path | None:
    """The last state confirmed for ONE instance, or None when there is none for it.

    A set is complete only when the manifest exists, names this very instance (hostname and creation date) and every kind it
    lists is there, so a copy cut short by a crash or a clean of the disk, or one left by an instance that was deleted and
    registered again, reads as "no set", never as a smaller one. It is also eligible: the record beside it names the generation of its manifest (see `Record`); a pending
    record counts only for `owner`, the run that set it.

    `uncertain`: a caller that must tell "there is none" from "it could not be read" passes a list; the `OSError` is appended when the manifest or the record read FAILED for a reason that
    proves nothing (`read_manifest_checked`). A missing or invalid manifest, no record, another instance's state, an incomplete state are observed and append nothing.
    """
    return _confirmed(root, instance, uncertain, owner)[0]


def _confirmed(root: Path, instance, uncertain: list | None, owner=None) -> tuple:
    """`(directory, manifest)` of the confirmed state, from ONE read of the manifest and ONE of the record; `(None, None)` when there is none."""
    directory = set_path(root, instance)
    manifest = _read(directory, uncertain)
    if manifest is None or not names_instance(manifest, instance) or not _selected(directory, manifest, owner, uncertain):
        return None, None
    return (directory, manifest) if _is_whole(directory, manifest) else (None, None)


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


def state_stamp(root: Path, instance, owner=None) -> str | None:
    """When the current state of `instance` was written (its manifest's `at`), to tell later that another writer replaced it. None when there is no eligible state (observed).

    Raises the `OSError` of a read that FAILED: a stamp that could not be read is not "no state" and never differs from another one, so a caller compares two stamps only when both were read.
    """
    uncertain: list = []
    manifest = _confirmed(root, instance, uncertain, owner)[1]
    if uncertain:
        raise uncertain[0]
    return manifest.get("at") if manifest else None


def holds_cache(root: Path, instance, owner=None) -> bool:
    """Whether the confirmed state of `instance` holds a cache: a whole state (`confirmed_set`) whose manifest lists `cache` and whose `cache` is a real directory, not a link.

    What a later restore sends as the cache of the instance; a state that lists none (`forget_cache` dropped it, `not_held`) gives a restore that reports itself incomplete.
    """
    directory, manifest = _confirmed(root, instance, None, owner)
    if not manifest or "cache" not in (listed_kinds(manifest) or []):
        return False
    return kind_directory(directory, manifest, "cache") is not None


# Why a host's round row says its older recovery copy is gone: an update of it was interrupted and nothing eligible was left (`discard_leftovers`).
COPY_NOT_USABLE = "an interrupted update left no usable recovery copy"


def discard_leftovers(root: Path, instance) -> bool:
    """Remove what an interrupted update of `instance` left beside its state (`<key>.old`, `<key>.new`). The caller holds `state_lock`. True when a `<key>.old` was there.

    For a writer that finds the host without an eligible state but with an older directory beside it: nothing eligible can come back from it (the record names no such generation), and it must not
    be left for a sweep to move around.
    """
    final = set_path(root, instance)
    old = final.with_name(final.name + ".old")
    found = old.exists() or old.is_symlink()
    for leftover in (old, final.with_name(final.name + ".new")):
        _remove(leftover)
    return found


def sweep_root(root: Path, unreadable: list | None = None) -> list[str]:
    """What an interrupted run left in the state root goes, after the last complete state it protected is put back. Caller holds `state_lock`.

    First, per instance: a swap (`install_set`) that stopped between its two renames leaves the old state as `<key>.old` and no `<key>`. The `.old` is put back as the state only when the
    final directory is missing or incomplete, the `.old` is a whole state of that very instance, AND the host's eligibility record is plain and names the generation of the `.old` manifest: a
    record that is pending (an update was in progress), names another generation (the `.old` is superseded: the install completed and only its cleanup failed), or is missing, restores
    nothing. A `.old` beside a whole final directory is superseded and goes, as is every `.new`. A directory whose manifest or record could not be READ proves nothing: that host keeps both
    directories (nothing is deleted or restored over the other) and its key is appended to `unreadable`. Then the rest of the root: captures whose writer is gone, the layout of earlier
    builds, stray files. A capture whose lock is held belongs to a writer that is running (a job-driven round between its
    capture and its promotion) and stays. Returns the keys that were recovered from `.old`.
    """
    recovered = []
    kept_aside = set()
    instances = root.joinpath("instances")
    if instances.is_dir():
        for old in sorted(instances.iterdir()):
            if not old.name.endswith(".old") or not old.is_dir():
                continue
            final = old.with_name(old.name[: -len(".old")])
            try:
                if _is_whole_state_of(final, final.name):
                    continue
                manifest = _whole_manifest_of(old, final.name)
                record, failure = read_record_checked(_record_beside(final))
                if failure is not None:
                    raise failure
                if manifest is not None and _eligible(record, manifest, None):
                    _remove(final)
                    old.replace(final)
                    recovered.append(final.name)
            except OSError:
                kept_aside.add(old.name)
                if unreadable is not None:
                    unreadable.append(final.name)
        for state in instances.iterdir():
            # `instances/` holds one directory per state, its `.new` and `.old`, and one regular file per eligibility record (`<key>.gen`): the record stays, it is what makes a state
            # eligible. A record temporary stays while its writer may still be running. Anything else that is not a directory is no state of ours.
            if state.name.endswith(RECORD_SUFFIX) and state.is_file():
                continue
            if _RECORD_TEMPORARY.fullmatch(state.name) and _younger_than(state, _STRAY_TEMPORARY_AGE):
                continue
            if state.name in kept_aside:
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


def _younger_than(path: Path, seconds: float) -> bool:
    try:
        return time() - path.lstat().st_mtime < seconds
    except OSError:
        return False


def _whole_manifest_of(directory: Path, key: str) -> dict | None:
    """The manifest of `directory` when it is a complete state that belongs to the instance whose directory name is `key`, else None. Raises the `OSError` of a manifest read that FAILED (it proves nothing).

    The creation date in the identity is a property of the registry row and is checked, as always, when the state is read
    for an instance (`confirmed_set`); here the hostname in it has to map to `key`, so a directory is never given the state
    of another instance.
    """
    manifest, failure = read_manifest_checked(directory)
    if failure is not None:
        raise failure
    if manifest is None or not isinstance(manifest.get("identity"), str):
        return None
    if instance_key(manifest["identity"].rsplit("|", 1)[0]) != key:
        return None
    return manifest if _is_whole(directory, manifest) else None


def _is_whole_state_of(directory: Path, key: str) -> bool:
    """Whether `directory` is a complete state that belongs to the instance whose directory name is `key` (`_whole_manifest_of`); raises the `OSError` of a manifest read that FAILED."""
    return _whole_manifest_of(directory, key) is not None


def key_of_entry(name: str) -> str:
    """The instance key a name in `<root>/instances` belongs to: its state, `<key>.old`, `<key>.new`, its record `<key>.gen` and a record temporary all start with it.

    A key never holds a dot (`instance_key` quotes them), so the first dot ends it.
    """
    return name.split(".", 1)[0]


def copier_with_content(source: Path, data: bytes):
    """The `copy_function` of a `copytree` that carries `data` in place of the bytes of the file `source`, and copies every other file as `copy2` does.

    The file is created exclusively (`open(..., "xb")`: never into a name that already exists, never through a link) with the mode and times of `source`.
    """

    def copy(src, dst, *, follow_symlinks=True):
        if Path(src) != source:
            return shutil_copy2(src, dst, follow_symlinks=follow_symlinks)
        with open(dst, "xb") as handle:
            handle.write(data)
        shutil_copystat(src, dst)
        return dst

    return copy


class NotInService(OSError):
    """The new state of a host is in place and whole, but the record that makes it eligible could not be written: it is not eligible for a put-back until the next successful push."""


def open_staging(path: Path) -> int:
    """Open the staging directory `path` (`<root>/instances/<key>.new`, just made) with every name below the trusted parent `O_DIRECTORY | O_NOFOLLOW`, and keep it open while the set is built.

    The caller passes the descriptor to `install_set(..., pinned=)` and closes it. `OSError(EINVAL)` when the path is not a real directory of the state.
    """
    descriptor = _open_below_trusted_parent(path)
    if descriptor is None:
        raise OSError(EINVAL, "the staging directory is not a real directory of the state")
    return descriptor


def install_set(staging: Path, final: Path, instance, kinds: list[str], source: str, not_held: tuple[str, ...] = (), pinned: int | None = None) -> None:
    """Make `staging` the state of `instance`: manifest last, then swap in with the old one kept until the new one is in place.

    The manifest carries a new `generation`. The caller holds `state_lock`, and the record of the host is pending (`begin_publication`) or gone: the record of the NEW generation is written here,
    as the very last step, once the new state is in place and is what was written (its manifest read back at the state path) and the old directory is removed. Any failure or kill before that
    leaves the older record, which names the older generation: the state at the path is no longer that one, so nothing is eligible, and no cleanup has to succeed. A worker that stops between the
    two renames leaves `<key>.old` and no `<key>`: its record is pending, and `sweep_root` brings nothing back. `NotInService` when the record cannot be written.

    `pinned` is the descriptor of the staging directory (`open_staging`) opened right after it was made and held through the copy and its check: the manifest is written through it, and the path
    must still name that very directory before the swap and again once it is at the state path, before anything reads it back or the record is written. A caller that passes none gets the directory
    the path names at the start of this call.

    `not_held` names the kinds the instance holds that this set could not capture (the cache, once `forget_cache` dropped it,
    or in a set an older build kept without one): a restore from it is incomplete and says so.
    """
    own = pinned is None
    descriptor = open_staging(staging) if own else pinned
    try:
        if not _names_directory(staging, descriptor):
            raise OSError(EINVAL, "the staging directory is no longer the one that was built, so it is not installed")
        os.fchmod(descriptor, 0o700)
        generation = new_generation()
        manifest = {
            "kinds": kinds,
            "not_held": list(not_held),
            "identity": instance_identity(instance),
            "source": source,
            "at": datetime.now().astimezone().isoformat(),
            "generation": generation,
        }
        with fdopen(
            os_open(SET_MANIFEST, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC, 0o600, dir_fd=descriptor), "w", encoding="utf-8"
        ) as handle:
            handle.write(dumps(manifest))
        previous = final.with_name(final.name + ".old")
        rmtree(previous, ignore_errors=True)
        if final.exists():
            final.replace(previous)
        staging.replace(final)
        # The directory at the state path must be the one that holds the checked copy, or nothing is read back or recorded.
        if not _names_directory(final, descriptor):
            raise OSError(EINVAL, "the directory at the state path is not the one that was built, so it is not put in service")
        if read_manifest(final) != manifest:  # VERIFY before the record: what is at the state path now is the state that was just written
            raise OSError(EINVAL, "the new state is not what was written once in place, so it is not put in service")
        rmtree(previous, ignore_errors=True)
        try:
            _write_record(_record_beside(final), generation)
        except OSError as exc:
            raise NotInService(exc.errno or EINVAL, "the eligibility record could not be written") from exc
    finally:
        if own:
            os_close(descriptor)


def promote_cache(root: Path, instance, cache: PinnedDirectory, failure: list | None = None, unmarked: list | None = None, owner=None) -> bool:
    """Make `cache` (the opened copy of what the instance was just sent at `/cache`, its reload confirmed) the cache of its state.

    Only an instance that HAS a state gets one: a cache alone is not a state (no configuration to restore it with), so for an
    instance with none this does nothing and returns False. The other kinds are carried over as they are, copied into a
    staging directory, and the set is swapped in whole, so a restore never sees half of an update. The current state is opened once
    (`open_state(..., pin=True)`) and each kind is copied from the directory `kind_directory` opened for it (`PinnedDirectory.copy_to`): a kind
    swapped for a link, or the state swapped for another directory, after the check is never followed, and a kind that holds a link leaving
    it or a socket is refused like a capture is. A state that listed the cache as not held now holds one. The caller holds `state_lock`.

    Pending first, record last: the host's record is pending for `owner` (`begin_publication`: a round sets it for every host before it sends anything, and the owner is its token; a caller
    that passes none is its own publication and begins it here) before anything of the state is read for the update or changed; `install_set` writes the record of the new generation as its last step.
    When the record cannot be set pending nothing is attempted: the state is left as it is, `unmarked` gets `True` (the caller says that an older cache may be put back) and the answer is False. A state that
    cannot be read (a read that failed proves no absence) is withdrawn (`withdraw`), and its error handed back. False when the set could not be built: the host stays pending, except that the older
    state is then rewritten as not holding the cache, with a generation of its own (`forget_cache_in`, relative to the directory that was opened) when that can be done whole. A pinned `cache` that is no longer what was sent from
    it is the same failure, and is raised (`CaptureChanged`) so that the caller can say that the cache changed after it was sent. A caller that wants to know WHY the build failed passes a
    list as `failure`: the exception that was swallowed is appended to it (its message is for the log, its `row_cause` for a run row). The return value means the same for every caller.
    """
    owner = Owner() if owner is None else owner
    uncertain: list = []
    try:
        current = confirmed_set(root, instance, uncertain, owner)
    except OSError as exc:
        uncertain.append(exc)
        current = None
    if current is None:
        if uncertain:
            # The state could not be inspected: it may be there and valid, and once reads recover a restore would select it. Withdrawing the record is the answer.
            if not withdraw(root, instance, owner) and unmarked is not None:
                unmarked.append(True)
            if failure is not None:
                failure.append(uncertain[0])
        return False
    if not begin_publication(root, instance, owner):  # PENDING FIRST: nothing below reads or changes the state before the host is pending
        if unmarked is not None:
            unmarked.append(True)
        return False
    staging = current.with_name(current.name + ".new")
    manifest = None
    pinned = None
    try:
        # The manifest is read again after `confirmed_set` validated one: this read must still be a valid manifest of THIS instance before it becomes the source
        # and the destination of a copy, or the state of another instance swapped in between would be stamped with this one's identity. The state is opened with it,
        # once: every kind below is copied from the directory that was checked, never from a path resolved again.
        manifest = open_state(current, instance, pin=True, owner=owner)
        if manifest is None:
            raise ValueError("the state is no longer the valid state of this instance")
        rmtree(staging, ignore_errors=True)
        staging.mkdir(mode=0o700, parents=True)
        pinned = open_staging(staging)  # held through the copy and the check: what is installed is the directory that holds the checked copy
        kinds = []
        for kind in listed_kinds(manifest) or []:
            if kind == "cache":
                continue  # replaced by the copy of what was sent, below
            source = kind_directory(current, manifest, kind)
            if source is None:
                # Listed, and no longer a real directory that can be opened: a state built without it would put back less than the instance was sent (a refused
                # `custom_configs` would stay on the instance) while reporting success.
                raise OSError(EINVAL, f"the state lists {kind} but it can no longer be opened, so it is not carried over")
            source.copy_to(staging.joinpath(kind))
            kinds.append(kind)
        cache.copy_to(staging.joinpath("cache"))  # the content that was sent, through the descriptors it was sent from
        kinds.append("cache")
        not_held = tuple(kind for kind in manifest.get("not_held") or [] if kind != "cache")
        # The set that is about to replace the state must be a state every reader accepts: `_is_whole` (what `confirmed_set` asks) finds every kind a real directory
        # and the instance's own configuration in it, a regular `nginx/variables.env` that is no link.
        if not _is_whole(staging, {"kinds": kinds, "not_held": list(not_held)}):
            raise OSError(EINVAL, "the staged state lacks a kind it lists or a regular nginx/variables.env, so it is not installed")
        install_set(staging, current, instance, kinds, f"{manifest.get('source', 'confirmed reload')}; cache from a job push", not_held, pinned=pinned)
    except Exception as exc:  # any failure of the build: the host stays marked; the older state predates what the instance runs, whatever the exception was
        rmtree(staging, ignore_errors=True)
        if manifest is not None and not isinstance(exc, NotInService):
            forget_cache_in(root, instance, manifest)
        if isinstance(exc, CaptureChanged):
            raise  # the state is already marked; the caller says why
        if failure is not None:
            failure.append(exc)
        return False
    finally:
        if pinned is not None:
            os_close(pinned)
        if manifest is not None:
            manifest.tree.close()
    return True


def _names_directory(path: Path, descriptor: int) -> bool:
    """Whether `path` (every name from the state root down opened without following a link) is the very directory the open `descriptor` is."""
    other = _open_below_trusted_parent(path)
    if other is None:
        return False
    try:
        mine, theirs = fstat(descriptor), fstat(other)
        return (mine.st_dev, mine.st_ino) == (theirs.st_dev, theirs.st_ino)
    finally:
        os_close(other)


def forget_cache_in(root: Path, instance, manifest) -> bool:
    """Record that the state of `instance` no longer holds the cache the instance runs, for a state that was opened and checked (`open_state(..., pin=True)`, `manifest.tree`):
    a restore from it reports itself incomplete. Everything is done relative to THAT directory. The caller has set the record of the host pending first (`begin_publication`): this is the
    update, and it writes the record of the rewritten state last.

    The manifest is replaced (a temporary created exclusively, then renamed over it, with a generation of its own) and the cache removed through the open descriptor, so a swap of the state path
    after the check is never followed. The older cache is removed with the manifest entry, never kept. The record is written only when the rewrite is done, the manifest read back through the
    open descriptor is the one written, and the path still names that directory and holds a whole state; a directory put at the path afterwards carries another generation and is not eligible.
    Any failure leaves the record as it was (pending), so the host has no recovery copy until the next successful push. Returns whether the rewritten state is in service. The caller holds `state_lock`.
    """
    tree = getattr(manifest, "tree", None)
    if tree is None or tree.closed:
        return False
    descriptor = tree.directory.fd
    temporary = f"{SET_MANIFEST}.{uuid4().hex}.tmp"
    try:
        listed = listed_kinds(manifest)
        if listed is None:
            raise OSError(EINVAL, "the manifest of the state names a kind that is not one")
        forgotten = dict(manifest)
        forgotten["kinds"] = [kind for kind in listed if kind != "cache"]
        forgotten["not_held"] = sorted({*(manifest.get("not_held") or []), "cache"})
        forgotten["generation"] = new_generation()
        with fdopen(
            os_open(temporary, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC, 0o600, dir_fd=descriptor), "w", encoding="utf-8"
        ) as handle:
            handle.write(dumps(forgotten))
        os.replace(temporary, SET_MANIFEST, src_dir_fd=descriptor, dst_dir_fd=descriptor)
        with suppress(FileNotFoundError):
            if S_ISDIR(os.stat("cache", dir_fd=descriptor, follow_symlinks=False).st_mode):
                rmtree("cache", ignore_errors=True, dir_fd=descriptor)
            else:
                os.unlink("cache", dir_fd=descriptor)
        if read_manifest(tree.directory) != forgotten or not _names_directory(tree.directory.path, descriptor) or not _is_whole(tree.directory.path, forgotten):
            return False
        _write_record(_record_beside(tree.directory.path), forgotten["generation"])
    except OSError:
        with suppress(OSError):
            os.unlink(temporary, dir_fd=descriptor)
        return False
    return True


def forget_cache(root: Path, instance, owner=None) -> bool:
    """`forget_cache_in` for a caller that holds no opened state: `confirmed_set` finds the state, `open_state(..., pin=True)` opens and verifies it ONCE, the host's record is set pending for
    `owner` (a caller that passes none is its own publication), and the cache is dropped relative to that directory, never to the path again.

    Returns whether the older cache is certainly out of use: True when there is no state (OBSERVED: an inspection that failed proves nothing, the record is withdrawn and its result is
    returned), or the host was set pending before the update; False when the record could not be set pending, in which case nothing was changed and the older state stays eligible. The caller holds `state_lock`.
    """
    owner = Owner() if owner is None else owner
    uncertain: list = []
    try:
        current = confirmed_set(root, instance, uncertain, owner)
    except OSError:
        return withdraw(root, instance, owner)
    if current is None:
        return not uncertain or withdraw(root, instance, owner)
    if not begin_publication(root, instance, owner):  # PENDING FIRST
        return False
    try:
        manifest = open_state(
            current, instance, pin=True, owner=owner
        )  # read again after `confirmed_set`: a state that is another instance's now is not rewritten
    except OSError:
        return True
    if manifest is None:
        return True
    try:
        forget_cache_in(root, instance, manifest)
        return True
    finally:
        manifest.tree.close()

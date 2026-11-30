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
from errno import EACCES, EAGAIN, EINVAL, ELOOP, ENOTDIR, ENXIO, EISDIR, errorcode
from fcntl import LOCK_EX, LOCK_NB, flock
from hashlib import sha256
from io import BytesIO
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
    link as os_link,
    open as os_open,
)
from os.path import lexists
from pathlib import Path
from re import compile as re_compile, escape as re_escape
from shutil import copy2 as shutil_copy2, copystat as shutil_copystat, copytree, rmtree
from stat import S_IMODE, S_ISDIR, S_ISFIFO, S_ISLNK, S_ISREG
from tarfile import FIFOTYPE, REGTYPE, SYMTYPE, TarFile, TarInfo
from time import monotonic, sleep
from urllib.parse import quote, urlsplit
from uuid import uuid4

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


def _one_line(line: str, limit: int = REFUSAL_MAX_LENGTH) -> str:
    """The text as ONE line of at most `limit` characters: a newline or a control character is shown escaped (`_printable`), and a longer text is cut with `...`."""
    line = _printable(line)
    return line if len(line) <= limit else line[: limit - 3] + "..."


def note_refusal(line: str) -> None:
    """Record the line a refusal logged, right before the job exits 2. Job side. Stored as one line (`_one_line`)."""
    _REFUSAL.append(_one_line(line))


def take_refusal() -> str | None:
    """Take the line the job that just ran recorded, if any, and forget it. Worker side: always taken, so a line never reaches a later run."""
    line = _REFUSAL[-1] if _REFUSAL else None
    _REFUSAL.clear()
    return line


# What a run that SUCCEEDED wants to say besides that: the recovery copy of an instance could not be kept. Nothing is owed (the push was applied), so it is not a deferral
# and does not take `JOB_DEFERRAL_PREFIX`, which the web UI renders as "waiting for an instance". Same crossing as the refusal (the job cannot see its own run row), same bound.
NOTICE_PREFIX = "notice: "
_NOTICE: list[str] = []


def note_notice(line: str) -> None:
    """Record a line for the run row of a run that is about to succeed. Job side, or the cache round's. One line, bounded (`_one_line`)."""
    _NOTICE.append(_one_line(line))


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
        note_notice(recovery_copy_notice(list(_UNKEPT), next(iter(_UNKEPT.values())), cache=True))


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


class _Fd:
    """The two things `TarFile.gettarinfo` asks of an open file: its descriptor (it stats that, never a name) and a label."""

    def __init__(self, descriptor: int, name: str):
        self._descriptor = descriptor
        self.name = name

    def fileno(self) -> int:
        return self._descriptor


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


def _tar_info_of_entry(tf: TarFile, status, arcname: str, member_type: bytes, target: str = "") -> TarInfo:
    """The member `TarFile.gettarinfo` would build for a symlink or a FIFO, from an `lstat` taken relative to an open directory (neither is ever opened)."""
    info = tf.tarinfo()
    info.name = arcname
    info.mode = S_IMODE(status.st_mode)
    info.uid, info.gid, info.size, info.mtime = status.st_uid, status.st_gid, 0, status.st_mtime
    info.type, info.linkname = member_type, target
    if pwd is not None:
        with suppress(KeyError):
            info.uname = pwd.getpwuid(info.uid)[0]
    if grp is not None:
        with suppress(KeyError):
            info.gname = grp.getgrgid(info.gid)[0]
    return info


def _open_below(name: str, flags: int, directory: int) -> int | None:
    """Open `name` (one component) relative to `directory` without following a link, or None when it is one, or no longer what it was listed as."""
    try:
        return os_open(name, flags | O_NOFOLLOW | O_CLOEXEC, dir_fd=directory)
    except OSError as exc:
        if exc.errno in (ELOOP, ENOTDIR, ENXIO, EISDIR):
            return None
        raise


def _scan_directory(descriptor: int, prefix: str, refuse, carry_fifo: bool) -> list:
    """What the walk may archive below the open directory, as `(name, type, detail)` in the order `TarFile.add` lists it: `dir` (detail: its own list), `link`
    (its target), `file`, `fifo`. Each entry is looked at with `lstat` relative to its parent descriptor and a directory is opened with `O_NOFOLLOW`; nothing else
    is opened. A socket, a device, a FIFO where none may be, and a name that is no longer what it was listed as are refused with `refuse(relative)`.
    """
    entries = []
    for name in sorted(os.listdir(descriptor)):
        relative = prefix + name
        status = os.stat(name, dir_fd=descriptor, follow_symlinks=False)
        if S_ISDIR(status.st_mode):
            below = _open_below(name, O_RDONLY | O_DIRECTORY, descriptor)
            if below is None:
                refuse(relative)
                continue
            try:
                entries.append((name, "dir", _scan_directory(below, relative + "/", refuse, carry_fifo)))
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
    tf.addfile(tf.gettarinfo(arcname=arcname, fileobj=_Fd(descriptor, arcname)))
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
        info = tf.gettarinfo(arcname=arcname, fileobj=_Fd(opened, arcname))
        if relative in overrides:
            # The member that carries this instance's own token: always a regular file with its own bytes, and never the target of a hard link member for a later name.
            data = overrides[relative]
            info.type, info.linkname, info.size = REGTYPE, "", len(data)
            if tf.inodes.get((status.st_ino, status.st_dev)) == arcname:
                del tf.inodes[(status.st_ino, status.st_dev)]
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

    def archive(self, tf: TarFile) -> None:
        """Add this directory to `tf` as `tf.add(realpath(path), arcname=".")` would, walking the descriptors and refusing what it must not follow.

        The configuration (`nginx`) is all or nothing: it is the one tree that cannot be put back in part, and `copytree` refused a special file in it before this
        walk existed, so anything refused there raises `OSError` and nothing is sent. Any other kind goes without what was refused, and the caller reports the
        restore as incomplete (`StateTree.refused`).

        The tree is scanned first and every link is judged on the scan (`_link_stays_inside`); only then are the members written, each one checked again against the
        scan. An override asked for (`with_override`) that is not in the archive exactly once as a regular file fails the archive, as does any change to a link the
        scan kept: both raise `OSError` before anything is sent.
        """
        met = []
        hashes = {}
        first = len(tf.members)

        def refuse(relative: str) -> None:
            entry = f"{self.kind}/{relative}" if self.kind else relative
            met.append(entry)
            if entry not in self._tree.refused:
                self._tree.refused.append(entry)

        configuration = self.kind == "nginx"
        entries = _scan_directory(self.fd, "", refuse, carry_fifo=not configuration)
        dropped = _refused_links(entries)
        for relative in dropped:
            refuse(relative)
        kept = _without(entries, "", set(dropped))
        tf.content_hashes = hashes
        try:
            _add_directory(tf, self.fd, ".", "", kept, refuse, self.overrides)
        finally:
            del tf.content_hashes
        # A link was judged against the other members of the scan (through the link it follows and the directories it crosses). One of them that is not what the
        # scan saw by the time it is written takes the ground from the links already archived through it, and they cannot be taken back: nothing is sent.
        if {f"./{relative}" for relative in _link_paths(kept, "")} != {m.name for m in tf.members if m.issym()}:
            raise OSError(EINVAL, f"{self.path} changed while it was read, so it is not sent")
        if met and configuration:
            names = ", ".join(_printable(name) for name in met[:5])
            refusal = CaptureHoldsLinks(EINVAL, f"{self.path} holds links that leave it or entries that are not regular files, so it is not sent: {names}")
            refusal.names = tuple(met[:5])
            raise refusal
        # Every override asked for is in the archive exactly once, as a regular file of its own length: an entry that vanished, or became a link or a directory, after
        # the caller read it would otherwise leave the archive without the instance's own credentials and with nothing refused.
        missing = [name for name in self.overrides if sum(m.name == f"./{name}" and m.isreg() for m in tf.members) != 1]
        if missing:
            raise OSError(
                EINVAL,
                f"{self.path} has no regular file {', '.join(_printable(name) for name in missing)} to carry the instance's own settings, so it is not sent",
            )
        self._tree.record(self.path, _sent_digest(tf.members[first:], hashes))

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
        entries = _scan_directory(self.fd, "", met.append, carry_fifo=self.kind != "nginx")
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
    return {"archive": source.archive} if isinstance(source, PinnedDirectory) else {}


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
    """The manifest of a state, or None when it is missing, unreadable, not an object, or not a regular file (a link or a FIFO is no manifest).

    `directory` is a path, or a `PinnedDirectory` (the opened state): then the manifest is read from that open directory, whatever its path names by now.
    """
    try:
        if isinstance(directory, PinnedDirectory):
            descriptor = open_regular_read(SET_MANIFEST, dir_fd=directory.fd)
        else:
            descriptor = open_regular_read(directory.joinpath(SET_MANIFEST))
        with fdopen(descriptor, encoding="utf-8") as handle:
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
    - for anything else, the exception's type name and, for an `OSError`, its `errno` name: `OSError (ENOENT)`, `KeyError`.
    """
    if isinstance(exc, CaptureChanged):
        return "the capture changed after it was sent"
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
    kind = "".join(char for char in type(exc).__name__ if char.isalnum() or char == "_")[:60] or "Exception"
    code = _errno_name(exc)
    return f"{kind} ({code})" if code else kind


def keep_failure_cause(exc) -> str:
    """Why a recovery copy could not be kept, in an operator's words, from `row_cause` (never the message of the exception; at most 120 characters, one line)."""
    return _one_line(row_cause(exc), 120)


def recovery_copy_notice(hosts: list, cause: str, *, cache: bool = False) -> str:
    """The one line of a run that succeeded and could not keep the recovery copy of `hosts`: what was applied, why, and what it means for a refused reload.

    `cache` is the cache round's wording (the copy of the configuration is still there, only the cache in it could not be updated).
    """
    names = _host_names(hosts)
    if cache:
        return (
            f"The cache was applied, but the recovery copy of {names} could not be updated with it ({cause}). "
            f"If a later reload is refused, the cache cannot be put back on {names} until the next successful push"
        )
    return (
        f"The configuration was applied, but the recovery copy of {names} could not be kept ({cause}). "
        f"If a later reload is refused, there is nothing to put back on {names} until the next successful push"
    )


def note_unkept_copies(instances: list, causes: dict) -> None:
    """Hand the worker the notice of a run that succeeded but could not keep the recovery copy of `instances` (nothing when the list is empty).

    `causes` maps a hostname to why (`keep_failure_cause`); the first instance's cause is the one said. Job side.
    """
    if not isinstance(instances, list) or not instances:
        return
    cause = causes.get(instances[0].get("hostname")) or "the copy could not be built"
    note_notice(recovery_copy_notice([str(instance.get("hostname", "unknown")) for instance in instances], cause))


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


def open_state(directory: Path, instance, *, pin: bool = False) -> dict | None:
    """The manifest of the state at `directory` when it may be sent to `instance`, read once; None when it may not be.

    What a restore asks before it decides anything about a state it found earlier: the path is still a real directory (a link is never followed to another
    state), its manifest is valid (`listed_kinds`) and names this instance (`names_instance`, the comparison `confirmed_set` makes). The caller uses the manifest
    returned for every decision up to its last send and reads it no more: a second read could be of another state. A directory that is not one has no manifest.

    With `pin` the state is opened ONCE for a send (`StateTree.open`) and the manifest is read, and every later question asked of it, through that open directory:
    the result is a `StateManifest` whose `tree` the caller closes after its last send. Without it nothing stays open and the answer is a plain dict.
    """
    if pin:
        tree = StateTree.open(directory)
        if tree is None:
            return None
        try:
            manifest = read_manifest(tree.directory)
            if manifest is None or listed_kinds(manifest) is None or not names_instance(manifest, instance):
                tree.close()
                return None
            return StateManifest(manifest, tree)
        except BaseException:
            tree.close()
            raise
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


def holds_cache(root: Path, instance) -> bool:
    """Whether the confirmed state of `instance` holds a cache: a whole state (`confirmed_set`) whose manifest lists `cache` and whose `cache` is a real directory, not a link.

    What a later restore sends as the cache of the instance; a state that lists none (`forget_cache` dropped it, `not_held`) gives a restore that reports itself incomplete.
    """
    directory = confirmed_set(root, instance)
    manifest = read_manifest(directory) if directory is not None else None
    if not manifest or "cache" not in (listed_kinds(manifest) or []):
        return False
    return kind_directory(directory, manifest, "cache") is not None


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
    were current. A pinned `cache` that is no longer what was sent from it is the same failure, and is raised (`CaptureChanged`, after the older state was marked)
    so that the caller can say that the cache changed after it was sent.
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
        if isinstance(cache, PinnedDirectory):
            cache.copy_to(staging.joinpath("cache"))  # the content that was sent, through the descriptors it was sent from
        else:
            copytree(cache, staging.joinpath("cache"), symlinks=True, copy_function=link_or_copy)
        kinds.append("cache")
        not_held = tuple(kind for kind in manifest.get("not_held") or [] if kind != "cache")
        install_set(staging, current, instance, kinds, f"{manifest.get('source', 'confirmed reload')}; cache from a job push", not_held)
    except (OSError, ValueError) as exc:
        rmtree(staging, ignore_errors=True)
        forget_cache(root, instance)
        if isinstance(exc, CaptureChanged):
            raise  # the state is already marked as not holding the cache; the caller says why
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

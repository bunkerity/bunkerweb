#!/usr/bin/env python3

from contextlib import closing
from datetime import datetime, timedelta
import re
from json import dumps, loads
from operator import itemgetter
from os import O_DIRECTORY, O_NOFOLLOW, O_RDONLY, close as os_close, fchown, fdopen, fstat, geteuid, getenv, open as os_open, replace
from os.path import join, sep
from pathlib import Path
from subprocess import PIPE, check_output, run
from shutil import copyfileobj, which
from sqlite3 import connect as sqlite_connect
from sys import exit as sys_exit, path as sys_path
from tempfile import TemporaryDirectory, TemporaryFile, mkstemp
from typing import Literal
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile
from zlib import error as zlib_error

for deps_path in [join(sep, "usr", "share", "bunkerweb", *paths) for paths in (("deps", "python"), ("utils",), ("db",))]:
    if deps_path not in sys_path:
        sys_path.append(deps_path)

from sqlalchemy import Enum, inspect, MetaData
from sqlalchemy.engine.url import make_url

from common_utils import acquire_db_lock as _acquire_db_lock, bytes_hash, DatabaseLockBusy, release_db_lock, safe_zip_extractall  # type: ignore  # noqa: F401
from Database import Database  # type: ignore
from logger import getLogger  # type: ignore
from model import Base  # type: ignore

LOGGER = getLogger("BACKUP")

BACKUP_DIR = Path(getenv("BACKUP_DIRECTORY", "/var/lib/bunkerweb/backups"))
# Database write probes create and drop test_<uuid4 hex>; other test_ tables are user data.
TEST_TABLE_PATTERN = re.compile(r"test_[0-9a-f]{32}")
POSTGRESQL_TEST_TABLE_PATTERN = "test_" + "[0-9a-f]" * 32
DUMP_ATTEMPTS = 5
STAMP_RE = re.compile(r"(\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2})")
STAMP_FORMAT = "%Y-%m-%d_%H-%M-%S"
DB_LOCK_FILE = Path(sep, "var", "lib", "bunkerweb", "db.lock")


def ensure_backup_dir(directory: Path = BACKUP_DIR) -> Path:
    """Create the backup directory and keep it owned by the user the product runs as.

    `bwcli plugin backup save` runs as root on a package install, the worker that rotates runs
    as nginx, and whoever creates this directory first owns it. A root-created one is readable
    but not writable by the worker, and unlinking a file needs write+execute on the DIRECTORY --
    so rotation died on `PermissionError: [Errno 13] ... backup-*.zip`, the backup count grew
    past BACKUP_ROTATION forever, and the only record of why sat in the worker journal.

    The reference owner is the product's state directory (`DB_LOCK_FILE.parent`,
    /var/lib/bunkerweb, which `src/linux/scripts/postinstall.sh` chowns to nginx), NOT the
    backup directory's own parent: a custom BACKUP_DIRECTORY under a root-owned parent would
    otherwise be aligned to root, which is the very bug this function exists to prevent.

    Everything after the mkdir is fd-bound, and that is a security requirement rather than a
    style choice. This runs as ROOT and nginx owns the parent, so nginx -- the uid the API, the
    UI, the worker and the Lua runtime all run as -- can replace `backups` with a symlink.
    `Path.mkdir(exist_ok=True)` does not raise on a symlink-to-directory, and `Path.stat()` and
    `os.chown()` both follow it, so a path-based chown here hands a compromised nginx the
    ownership of any directory it can name -- `/etc`, and from there `/etc/ld.so.preload`. An
    `is_symlink()` pre-check does not close it either; the swap can happen between the check and
    the chown. `O_NOFOLLOW` refuses a symlinked final component outright and `fchown` acts on
    the object the descriptor already holds, so there is no window and no second lookup.
    `lchown` is NOT the fix: it would chown the link and leave rotation broken.

    A refused or impossible chown is a warning, not a failure -- the caller needs the directory,
    and a backup that cannot rotate still beats no backup. The archives themselves may stay
    root-owned; nothing needs to open them for writing.
    """
    directory.mkdir(parents=True, exist_ok=True)
    if geteuid() != 0:
        return directory
    reference = DB_LOCK_FILE.parent
    try:
        owner = reference.stat()
        fd = os_open(directory, O_RDONLY | O_NOFOLLOW | O_DIRECTORY)
        try:
            current = fstat(fd)
            if (current.st_uid, current.st_gid) != (owner.st_uid, owner.st_gid):
                fchown(fd, owner.st_uid, owner.st_gid)
        finally:
            os_close(fd)
    except OSError as e:
        LOGGER.warning(f"Could not align the ownership of {directory} with {reference}: {e}")
    return directory


def mysql_client_command(operation: Literal["dump", "restore"]) -> tuple[str, bool]:
    """Pick the client binary and report whether it is the MariaDB one.

    MySQL 9 dropped the `mysql`/`mysqldump` symlinks some images used to ship, and the MariaDB
    and MySQL clients disagree on TLS flags, so the caller needs to know which family it got.
    """
    mariadb_command = "mariadb-dump" if operation == "dump" else "mariadb"
    if which(mariadb_command):
        return mariadb_command, True
    return ("mysqldump" if operation == "dump" else "mysql"), False


def mysql_client_info(command: str, mariadb_client: bool) -> tuple[bool, bool]:
    mysql8_client = False
    if which(command):
        version = check_output([command, "--version"], text=True)
        mariadb_client = "MariaDB" in version
        # Older clients report their server-compatible version after Distrib, not Ver.
        client_version = re.search(r"\bDistrib (\d+)\.", version) or re.search(r"\bVer\s+(\d+)\.", version)
        mysql8_client = not mariadb_client and client_version is not None and int(client_version[1]) >= 8
    return mariadb_client, mysql8_client


def mysql_connection_args(query_args, mariadb_client: bool, mysql8_client: bool = False) -> list[str]:
    """Translate the DATABASE_URI query string into client flags.

    `query_args` values arrive as a tuple when the same key appears more than once in the URI,
    so take the last one rather than formatting the tuple into the command line.
    """
    args = []
    ssl = query_args.get("ssl")
    if isinstance(ssl, tuple):
        ssl = ssl[-1]
    ssl = str(ssl).lower() if ssl is not None else None

    if ssl == "true":
        args.append("--ssl-mode=REQUIRED" if mysql8_client else "--ssl")
    elif ssl == "false":
        args.append("--ssl-mode=DISABLED" if mysql8_client else "--skip-ssl")
    elif mariadb_client:
        # MariaDB clients verify opportunistic TLS by default. MySQL's generated
        # certificate is self-signed, so keep encryption but skip verification
        # unless DATABASE_URI explicitly requests SSL.
        args.append("--skip-ssl-verify-server-cert")

    charset = query_args.get("charset")
    if isinstance(charset, tuple):
        charset = charset[-1]
    if charset:
        args.extend(["--default-character-set", str(charset)])
    return args


def acquire_db_lock(timeout: float = 30.0) -> int:
    """Take the database lock (`flock`, see common_utils) to prevent concurrent access to the database.

    Returns the handle to pass to release_db_lock(); raises DatabaseLockBusy when another process
    still holds the lock after `timeout` seconds.
    """
    return _acquire_db_lock(
        DB_LOCK_FILE, timeout=timeout, on_wait=lambda: LOGGER.warning(f"Database is locked, waiting for it to be unlocked (timeout: {timeout:g}s) ...")
    )


def sorted_backups(backup_dir: Path = BACKUP_DIR) -> list:
    """Backup archives, oldest first.

    Sorting by name looks like sorting by date because the timestamp is in the name, but the
    engine comes first: `backup-sqlite-2026-01-01_00-00-00.zip` sorts after every
    `backup-mariadb-*` whatever the dates are. A directory that saw more than one engine --
    a SQLite install migrated to MariaDB, or the backup test suite -- therefore had
    `bwcli plugin backup restore` pick the newest SQLite dump instead of the newest backup,
    and rotation delete the newest MariaDB one as if it were the oldest file.
    """

    def _key(path: Path):
        stamp = STAMP_RE.search(path.name)
        # A name without a timestamp is not ours; mtime keeps it in a sane place instead of
        # sorting every one of them together at one end.
        return stamp.group(1) if stamp else datetime.fromtimestamp(path.stat().st_mtime).strftime(STAMP_FORMAT)

    return sorted(backup_dir.glob("backup-*.zip"), key=_key)


def backup_time(backup: Path) -> datetime:
    """When a backup was taken.

    Same source of truth as `sorted_backups` -- the timestamp in the name, `mtime` for a name
    that has none -- read as a date instead of as a sort key. The stamp is written without an
    offset (`backup_database` formats a local time), so it is read back as local time, exactly
    like `bwcli plugin backup list` does.

    A stamp that MATCHES the pattern but is not a real date (`2026-02-30_00-00-00`) counts as a
    name with no timestamp, not as an error. Rotation is the only caller, and letting `strptime`
    raise here took the whole job down -- on the default FIFO path too -- which skipped
    `update_cache_file`, froze the manifest date, and left `already_done` false forever: a full
    dump on every run and rotation never running again, from one malformed file name.
    """
    stamp = STAMP_RE.search(backup.name)
    if stamp:
        try:
            return datetime.strptime(stamp.group(1), STAMP_FORMAT).astimezone()
        except ValueError:
            LOGGER.warning(f"Backup {backup.name} carries an impossible date, falling back to its modification time")
    return datetime.fromtimestamp(backup.stat().st_mtime).astimezone()


def period_index(taken: datetime, period: timedelta) -> int:
    """Which backup period a timestamp falls in -- the Hanoi session counter, derived not stored."""
    return int(taken.timestamp() // period.total_seconds())


def newest_per_period(dated_backups: list, period: timedelta) -> dict:
    """The last backup of each period, by period index.

    Two backups in one period -- a manual `bwcli plugin backup save` beside the scheduled one --
    are a single restore point as far as rotation is concerned, and the freshest of them is it.
    """
    by_period = {}
    for taken, backup in sorted(dated_backups, key=itemgetter(0)):
        by_period[period_index(taken, period)] = backup
    return by_period


def hanoi_keep(dated_backups: list, rotation: int, period: timedelta) -> set:
    """The backups the Tower of Hanoi ladder protects -- never more than `rotation` of them.

    Classic Hanoi rotation is the medium reused every `2^k` sessions. The session counter is
    derived from the timestamp (`floor(taken / period)`) instead of stored, so nothing has to
    survive a restore for the ladder to keep working. Level `k` cuts the timeline into fixed
    blocks of `2^k` periods and keeps the OLDEST backup of each of its two most recent non-empty
    blocks; level 0's blocks are single periods, so it keeps the last two. The newest backup is
    pinned on top of that, which is what covers `rotation = 1`, where there are no levels at all.

    Three decisions carry this design, and each of them is the difference between an exponential
    ladder and something that only looks like one:

    * The blocks are anchored on an ABSOLUTE grid, not on windows measured back from `now`. Block
      membership is then a property of the file itself, so a backup that falls out of the ladder
      can never be wanted again and deleting it is safe forever. Windows measured from `now`
      cannot promise that -- whichever backup such a window protects, the ones that would have
      refilled it are the ones being deleted, so the deep tiers empty out and stay empty. Only
      walking a long sequence shows it (`tests/unit/backup/test_hanoi_rotation.py`).
    * A level takes a backup from each of its two most recent non-empty BLOCKS, not the backups
      whose index divides `2^k` exactly. Divisibility works only while backups are perfectly
      regular; after a scheduler outage, or in a directory of manual backups, nothing lands on a
      grid point at all and a ladder built on divisibility protects none of it.
    * It takes the OLDEST backup of the block, not the newest. The oldest of the previous block
      is at least `2^k` periods back, so level `k` is guaranteed to reach that far and the levels
      spread out exponentially. The newest of that block can be one single period back, and then
      the levels pile up on each other: measured over 2100 periods, `rotation = 12` collapses from
      a depth of 1049 periods to 26, and `rotation = 24` keeps one point at 2074 and NOTHING
      between 26 and it.

    Each level costs at most one file more than the level below it -- its newer keeper is the
    oldest backup of the current block, which is also the oldest backup of a block the level
    below already keeps -- so `2 + (levels - 1)` bounds the whole ladder. That is why `levels` is
    `rotation - 1`: it is exactly what the operator's file budget pays for.
    """
    by_period = newest_per_period(dated_backups, period)
    if not by_period:
        return set()

    indices = sorted(by_period)
    kept = {by_period[indices[-1]]}
    for level in range(max(0, rotation - 1)):
        block_size = 1 << level
        oldest_of_block = {}
        for index in indices:
            oldest_of_block.setdefault(index // block_size, index)
        kept.update(by_period[oldest_of_block[block]] for block in sorted(oldest_of_block)[-2:])
    return kept


def hanoi_rank(index: int, indices: list, levels: int) -> tuple:
    """How close a period came to the ladder: `(level, blocks behind the newest)`, its best.

    A block 0 or 1 behind the newest is a block the ladder keeps, so a victim's best rank is 2 or
    more -- and which level it came closest on is the one thing that tells an operator whether a
    file was one backup away from being kept or nowhere near it.
    """
    best = (0, len(indices))
    for level in range(max(1, levels)):
        block_size = 1 << level
        blocks = sorted({other // block_size for other in indices}, reverse=True)
        rank = blocks.index(index // block_size)
        if rank < best[1]:
            best = (level, rank)
    return best


def rotation_victims(dated_backups: list, rotation: int, strategy: str = "hanoi", period: timedelta = timedelta(days=1)) -> list:
    """The backups rotation gives up, each with the reason to log.

    Pure: it reads `(taken_at, path)` pairs and nothing else -- not the current time, so a run
    delayed by hours makes exactly the same decision as one on schedule, and not the filesystem.
    Resolving a backup's date is the caller's job and `backup_time` is where a `stat()` can
    happen, for the archives whose name carries no usable timestamp.

    Both strategies give up exactly `count - rotation` files, so `hanoi` can never delete MORE
    than the FIFO rotation that shipped before it would have for the same inputs -- they differ
    only in WHICH files they pick. FIFO gives up the oldest ones. Hanoi gives up whatever its
    ladder does not need, oldest first.

    `hanoi` is the default, here and in `plugin.json`: the two defaults are deliberately the same
    value so that a caller who omits `strategy` gets the policy the product actually ships. Any
    other value -- including a typo the setting's `select` regex would have rejected -- is FIFO,
    which is the conservative half of a choice that deletes the same number of files either way.
    """
    ordered = sorted(dated_backups, key=itemgetter(0))
    excess = len(ordered) - rotation
    if excess <= 0:
        return []

    if strategy != "hanoi":
        return [(backup, f"oldest of {len(ordered)} backups, over the rotation limit of {rotation}") for _, backup in ordered[:excess]]

    kept = hanoi_keep(ordered, rotation, period)
    by_period = newest_per_period(ordered, period)

    # The ladder asks for fewer files than the operator allows until the deep levels fill up --
    # reaching level k takes 2^k periods. The rest of the quota is not spent explicitly: taking
    # only `excess` victims, oldest first, leaves exactly the most recent unladdered backups
    # standing, which is the granularity near the present #3271 asks for.
    indices = sorted(by_period)
    victims = []
    for taken, backup in ordered:
        if backup in kept:
            continue
        index = period_index(taken, period)
        # A backup that is not the last of its period costs nothing to give up -- a newer copy of
        # the same period is still there -- so those go before anything that is a period's last.
        last_of_period = backup is by_period[index]
        if not last_of_period:
            reason = f"period {index} already has a newer backup"
        else:
            level, rank = hanoi_rank(index, indices, rotation - 1)
            reason = f"period {index} is off the Hanoi ladder: closest at level {level} (blocks of {1 << level} period(s)), {rank} blocks behind the newest, and only the last 2 are kept"
        victims.append((last_of_period, taken, backup, reason))
    victims.sort(key=itemgetter(slice(None, 2)))
    return [(backup, reason) for _, _, backup, reason in victims[:excess]]


def rotate_backups(backups: list, rotation: int, strategy: str = "hanoi", period: timedelta = timedelta(days=1)) -> list:
    """Delete the backups the rotation policy gives up. Returns what was deleted."""
    victims = rotation_victims([(backup_time(backup), backup) for backup in backups], rotation, strategy, period)
    LOGGER.info(
        f"Backup rotation ({strategy}): {len(backups)} backup(s) present, limit {rotation}, removing {len(victims)}, keeping {len(backups) - len(victims)}"
    )
    for backup, reason in victims:
        LOGGER.warning(f"Removing old backup file: {backup}, {reason} ...")
        backup.unlink()
    return [backup for backup, _ in victims]


def update_cache_file(db: Database, backup_dir: Path, keep_date: bool = False) -> str:
    """Update the cache file in the database. `keep_date` refreshes the inventory only, for a run that made no backup."""
    backup_data = loads(db.get_job_cache_file("backup-data", "backup.json") or "{}")
    backup_data["files"] = sorted([file.name for file in backup_dir.glob("backup-*.zip")])
    if not keep_date or "date" not in backup_data:
        backup_data["date"] = datetime.now().astimezone().isoformat()
    content = dumps(backup_data, indent=2).encode()
    checksum = bytes_hash(content)
    err = db.upsert_job_cache(None, "backup.json", content, job_name="backup-data", checksum=checksum)
    if err:
        LOGGER.error(f"Failed to update the backup.json cache file: {err}")
        return err

    LOGGER.info("Backup cache file updated successfully")
    return ""


def write_backup_archive(backup_file: Path, member_name: str, payload: bytes) -> None:
    """Publish a backup archive atomically: build under `.zip.tmp`, then rename.

    Writing straight to the final name published a HALF-WRITTEN archive under a name every
    other part of the feature treats as a finished backup. A killed run therefore produced a
    truncated file that `update_cache_file` listed (:46), `bwcli restore` offered, and -- worst
    -- that counted toward BACKUP_ROTATION, so rotation deleted a GOOD backup to make room for
    a corrupt one (jobs/backup-data.py:93-105). At-least-once delivery makes that failure more
    frequent, but it was never dependent on it.

    `os.replace` is atomic within a directory, so the final name only ever appears complete;
    `backup-*.zip` does not match the temporary name, so an interrupted run is inert until the
    job sweeps it. The chmod deliberately happens BEFORE the rename: the payload is a full
    database dump, and chmod-after would publish it world-readable for the length of a syscall.
    """
    # mkstemp: 0600 from the first byte whatever the umask, and always a new file, so nothing already there is followed or reused.
    fd, tmp_name = mkstemp(prefix=f"{backup_file.stem}.", suffix=".zip.tmp", dir=backup_file.parent)
    tmp_file = Path(tmp_name)
    with fdopen(fd, "wb") as archive, ZipFile(archive, "w", compression=ZIP_DEFLATED) as zipf:
        zipf.writestr(member_name, payload)

    tmp_file.chmod(0o600)
    replace(tmp_file, backup_file)


def backup_database(current_time: datetime, db: Database = None, backup_dir: Path = BACKUP_DIR):
    """Backup the database."""
    db = db or Database(LOGGER)

    database_url = make_url(db.database_uri)
    database: Literal["sqlite", "mariadb", "mysql", "postgresql", "oracle"] = database_url.drivername.split("+")[0]
    backup_file = backup_dir.joinpath(f"backup-{database}-{current_time.strftime('%Y-%m-%d_%H-%M-%S')}.zip")
    LOGGER.debug(f"Backup file path: {backup_file}")

    # Get table names from the SQLAlchemy model
    model_tables = list(Base.metadata.tables.keys())
    LOGGER.info(f"Backing up {len(model_tables)} tables defined in the model")

    for attempt in range(1, DUMP_ATTEMPTS + 1):
        if database == "sqlite":
            db_path = Path(database_url.database)

            LOGGER.info("Creating a backup for the SQLite database ...")

            # A full snapshot preserves indexes, views, triggers and sequences while excluding probes.
            with TemporaryDirectory() as tmp_dir:
                snapshot = Path(tmp_dir, "snapshot.sqlite3")
                with closing(sqlite_connect(db_path.as_posix())) as source, closing(sqlite_connect(snapshot.as_posix())) as copy:
                    source.backup(copy)
                    for (table,) in copy.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall():
                        if TEST_TABLE_PATTERN.fullmatch(table):
                            copy.execute(f'DROP TABLE "{table}"')
                    copy.commit()
                proc = run(
                    ["sqlite3", snapshot.as_posix(), ".dump"],
                    stdout=PIPE,
                    stderr=PIPE,
                    env={"PATH": getenv("PATH", ""), "PYTHONPATH": getenv("PYTHONPATH", "")},
                )
        else:
            url = make_url(db.database_uri)
            db_user = url.username or ""
            db_password = url.password or ""
            db_host = url.host or ""
            db_port = str(url.port) if url.port else ""
            db_database_name = url.database or ""
            db_query_args = url.query if hasattr(url, "query") else {}

            if database in ("mariadb", "mysql"):
                LOGGER.info("Creating a backup for the MariaDB/MySQL database ...")

                dump_bin, mariadb_client = mysql_client_command("dump")
                mariadb_client, mysql8_client = mysql_client_info(dump_bin, mariadb_client)
                inspector = inspect(db.sql_engine)
                cmd = [
                    dump_bin,
                    "-h",
                    db_host,
                    "-u",
                    db_user,
                    db_database_name,
                    # Explicit names prevent disappearing write probes from reaching the dump client.
                    *(name for name in (*inspector.get_table_names(), *inspector.get_view_names()) if not TEST_TABLE_PATTERN.fullmatch(name)),
                ]
                if db_port:
                    cmd.extend(["-P", db_port])

                # Add options to handle large data and improve compatibility
                cmd.extend(
                    [
                        "--single-transaction",  # Consistent backup for InnoDB
                        "--triggers",  # Include triggers
                        "--events",  # Include events
                        "--no-tablespaces",  # Avoid requiring the global PROCESS privilege
                        "--max_allowed_packet=2147483648",  # 2GB max packet size
                        "--quick",  # Retrieve rows one at a time
                        "--lock-tables=false",  # Don't lock tables
                        "--skip-add-locks",  # Don't add LOCK TABLES statements
                        "--default-character-set=utf8mb4",  # Use utf8mb4 charset
                        "--add-drop-table",  # Ensure DROP TABLE before CREATE
                    ]
                )

                # mariadb-dump reads mysql.proc for routines, which MySQL 8 no longer has.
                if not mariadb_client or database == "mariadb":
                    cmd.append("--routines")

                if mysql8_client:
                    cmd.extend(
                        [
                            "--column-statistics=0",  # MariaDB has no information_schema.COLUMN_STATISTICS.
                            "--set-gtid-purged=OFF",  # Avoid FLUSH privileges and global GTID statements.
                        ]
                    )

                cmd.extend(mysql_connection_args(db_query_args, mariadb_client, mysql8_client=mysql8_client))

                proc = run(
                    cmd,
                    stdout=PIPE,
                    stderr=PIPE,
                    env={"MYSQL_PWD": db_password, "PATH": getenv("PATH", ""), "PYTHONPATH": getenv("PYTHONPATH", "")},
                )
            elif database == "postgresql":
                LOGGER.info("Creating a backup for the PostgreSQL database ...")

                cmd = [
                    "pg_dump",
                    "-h",
                    db_host,
                    "-U",
                    db_user,
                    db_database_name,
                    "-w",
                    "--no-password",
                ]
                if db_port:
                    cmd.extend(["-p", db_port])

                # Add options to handle large data and improve compatibility
                cmd.extend(
                    [
                        "--clean",  # Include DROP statements for existing objects
                        "--if-exists",  # Avoid errors if objects do not exist
                        "--no-owner",  # Skip ownership commands
                        "--no-privileges",  # Skip privilege commands
                        "--format=plain",  # Plain text format
                        f"--exclude-table={POSTGRESQL_TEST_TABLE_PATTERN}",
                        "--verbose",  # Verbose output for debugging
                    ]
                )

                # Apply additional arguments from query parameters
                pg_env = {"PGPASSWORD": db_password}
                for key, value in db_query_args.items():
                    if key == "sslmode":
                        pg_env["PGSSLMODE"] = value
                    elif key == "sslrootcert":
                        pg_env["PGSSLROOTCERT"] = value
                proc = run(
                    cmd,
                    stdout=PIPE,
                    stderr=PIPE,
                    env={"PATH": getenv("PATH", ""), "PYTHONPATH": getenv("PYTHONPATH", "")} | pg_env,
                )
            elif database == "oracle":
                LOGGER.warning("Creating a database backup for Oracle is not supported")
                return db

        if proc.returncode == 0:
            break

        # Only disappearing write probes warrant retrying; other errors fail immediately.
        stderr = proc.stderr.decode(errors="replace") if proc.stderr else ""
        if attempt == DUMP_ATTEMPTS or not TEST_TABLE_PATTERN.search(stderr):
            LOGGER.error(f"Failed to dump the database: {stderr}")
            sys_exit(1)

    write_backup_archive(backup_file, backup_file.with_suffix(".sql").name, proc.stdout)

    LOGGER.info(f"💾 Backup {backup_file.name} created successfully in {backup_dir}")
    return db, backup_file


SQL_CHUNK = 1 << 16
POSTGRESQL_BLOCK_EDGE = re.compile(rb"/\*|\*/")
BLOCK_END = re.compile(rb"\*/")


def sql_has_statement(sql, engine: str) -> bool:
    """Tell whether an SQL stream holds a character the `engine` executes outside any comment, in constant memory.

    Comment syntax per engine (vendor documentation):
    - MySQL, MariaDB: `#` and `-- ` (the second dash needs a following whitespace or control character) run to the
      end of the line; `/* */` does not nest.
    - PostgreSQL: `--` runs to the end of the line, `#` is an operator character, and `/* */` nests
      ("These block comments nest, as specified in the SQL standard").
    - SQLite: `--` runs to the end of the line, `/* */` does not nest, `#` is not a comment.
    An executable comment (`/*! ... */`, `/*M! ... */`) is a comment here on every engine: a server skips one gated
    above its version and runs nothing, so it cannot vouch for a dump. Every dump BunkerWeb writes holds a plain
    `DROP`, `CREATE TABLE` or `INSERT` (the `mysqldump` header is the only executable comment before them).
    """
    mysql = engine in ("mysql", "mariadb")
    block_edge = POSTGRESQL_BLOCK_EDGE if engine == "postgresql" else BLOCK_END
    state, depth, buf = "code", 0, b""
    while True:
        chunk = sql.read(SQL_CHUNK)
        final = not chunk
        buf += chunk
        i, n = 0, len(buf)
        while i < n:
            if state == "line":
                end = buf.find(b"\n", i)
                if end < 0:
                    i = n
                    break
                i, state = end + 1, "code"
            elif state == "block":
                edge = block_edge.search(buf, i)
                if not edge:
                    # Keep the last byte: it can be the first half of an edge split across two chunks.
                    i = max(i, n - 1)
                    break
                depth += 1 if edge.group() == b"/*" else -1
                i = edge.end()
                state = "block" if depth else "code"
            else:
                # A token is up to three bytes long (`--` and the byte after it): wait for them unless this is the end.
                if n - i < 3 and not final:
                    break
                char = buf[i : i + 1]
                if char.isspace() or char == b";":
                    i += 1
                elif buf.startswith(b"--", i):
                    follower = buf[i + 2 : i + 3]
                    if mysql and follower > b" ":
                        return True
                    i, state = i + 2, "line"
                elif char == b"#" and mysql:
                    i, state = i + 1, "line"
                elif buf.startswith(b"/*", i):
                    i, state, depth = i + 2, "block", 1
                else:
                    return True
        if final:
            return False
        buf = buf[i:]


def check_backup_engine(backup_file: Path, database: str) -> str:
    """Validate the engine tag and every archive member before clearing the database."""
    stem = backup_file.stem.split("-")
    source = stem[1] if len(stem) > 2 and stem[0] == "backup" else ""
    if source != database:
        return f"it was taken from {source or 'an unknown'} database engine, not {database}"

    sql_name = backup_file.with_suffix(".sql").name
    try:
        with ZipFile(backup_file, "r") as zipf:
            if sql_name not in zipf.namelist():
                return f"it does not contain {sql_name}"
            corrupted = zipf.testzip()
            if corrupted:
                return f"its member {corrupted} is corrupted"
            # Only the clearing statements would run against an SQL member with nothing to import.
            with zipf.open(sql_name) as sql:
                if not sql_has_statement(sql, database):
                    return f"{sql_name} holds no SQL statement"
    except (BadZipFile, OSError, EOFError, zlib_error) as e:
        return f"it cannot be read: {e}"
    return ""


def quote_identifier(name: str, quote: str) -> str:
    return quote + name.replace(quote, quote * 2) + quote


def clearing_statements(db: Database, database: str) -> bytes:
    """SQL that drops every table the database holds, to run in the same client session as the restore.

    `Base.metadata` names only the tables the CURRENT model declares, which is not what the database
    holds: a table from an older release that a later migration renamed or dropped
    (`bw_ui_user_columns_preferences` until the 1.7 migration renamed it), a table a plugin extension
    created, or `alembic_version`. The dump only drops what it contains, and a leftover table's foreign
    key into a model table fails that table's DROP -- on PostgreSQL the whole restore then raises, on
    MariaDB/MySQL it dies partway. Reflecting the live schema gives the database's own dependency
    graph, and one `DROP TABLE` naming every table needs no order.

    This is returned as text for the restore client's own input instead of being executed here, so it
    shares the client's fate: PostgreSQL runs the restore in one transaction (a failure rolls the drops
    back), and for MariaDB/MySQL, which commit DDL, the caller replays the pre-restore dump.

    KNOWN GAP: only tables. A leftover VIEW (or function, procedure, trigger) is invisible to reflection
    and still blocks the drop of a table it depends on. No BunkerWeb code creates one today.
    """
    leftovers = MetaData()
    # A failed MariaDB/MySQL import leaves a half-built schema, and with foreign key checks off a child
    # table can exist before its parent: resolving foreign keys would then raise NoSuchTableError.
    # Only names and column types are read here.
    leftovers.reflect(bind=db.sql_engine, resolve_fks=False)
    if not leftovers.tables:
        return b""

    if database == "postgresql":
        quote = '"'
    else:
        quote = "`"
    drop = "DROP TABLE IF EXISTS " + ", ".join(quote_identifier(table.name, quote) for table in leftovers.tables.values()) + ";\n"
    if database != "postgresql":
        return f"SET FOREIGN_KEY_CHECKS=0;\n{drop}".encode()

    # Reflection carries ENUM types along with the columns that use them, and the dump only drops the
    # types it contains.
    types = dict.fromkeys(
        quote_identifier(column.type.name, quote)
        for table in leftovers.tables.values()
        for column in table.columns
        if isinstance(column.type, Enum) and column.type.name
    )
    return (drop + "".join(f"DROP TYPE IF EXISTS {name};\n" for name in types)).encode()


def restore_database(backup_file: Path, db: Database = None, *, rollback_file: Path = None) -> Database:
    """Restore the database from a backup.

    Nothing is dropped before the import can fail: a restore that fails leaves the live database as it
    was. SQLite imports into a private database and replaces the live contents only once that worked;
    PostgreSQL drops and imports in one transaction; MariaDB/MySQL cannot roll DDL back, so a failed
    import replays `rollback_file`, the dump taken just before the restore.
    """
    db = db or Database(LOGGER)
    database_url = make_url(db.database_uri)
    database: Literal["sqlite", "mariadb", "mysql", "postgresql", "oracle"] = database_url.drivername.split("+")[0]

    # Each dump speaks its own engine's dialect, and the restore clears the database first, so
    # feeding it the wrong one empties the database and then dies partway through the import
    # ("PRAGMA foreign_keys=OFF" is a syntax error to mysql). Backups of several engines share
    # one directory as soon as an install is migrated, so refuse before anything is destroyed.
    refusal = check_backup_engine(backup_file, database)
    if refusal:
        LOGGER.error(f"Refusing to restore {backup_file}, {refusal}. The database was left untouched")
        sys_exit(1)

    # Oracle has no restore path -- the branch that used to say so sat *after* the clearing step,
    # so asking for one wiped the database and then returned "not supported", destroying everything
    # and restoring nothing. Refusing here, before anything is dropped, is the same shape as the
    # engine-tag guard above: a restore that cannot finish must not start.
    if database == "oracle":
        LOGGER.error("Restoring a database backup for Oracle is not supported, aborting before the database is cleared")
        sys_exit(1)

    if database == "sqlite":
        LOGGER.info("Restoring the SQLite database ...")
        # The dump is imported into a private database and then copied over the live one, so the live
        # file is never cleared first. The copy replaces EVERY object, which is what clears tables no
        # model declares (a plugin extension's) and views, and it restores the migration revision the
        # backup holds. `.dump` writes plain CREATE TABLE with no DROP, so importing straight into the
        # live file would fail on "table already exists".
        with TemporaryDirectory() as tmp_dir, closing(sqlite_connect(database_url.database)) as live:
            staged = Path(tmp_dir, "restore.sqlite3")
            # SQLite cannot copy pages of a different size into a WAL database.
            page_size = live.execute("PRAGMA page_size").fetchone()[0]
            # Some sqlite3 versions skip stdin when -bail and -cmd are combined.
            with TemporaryFile(dir=tmp_dir) as sql:
                sql.write(f"PRAGMA page_size={page_size};\n".encode())
                with ZipFile(backup_file) as archive, archive.open(backup_file.with_suffix(".sql").name) as dump:
                    copyfileobj(dump, sql)
                sql.seek(0)
                proc = run(
                    ["sqlite3", "-bail", str(staged)],
                    stdin=sql,
                    stdout=PIPE,
                    stderr=PIPE,
                    env={"PATH": getenv("PATH", ""), "PYTHONPATH": getenv("PYTHONPATH", "")},
                )
            if proc.returncode == 0:
                with closing(sqlite_connect(staged)) as source:
                    if not source.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' LIMIT 1").fetchone():
                        LOGGER.error("Refusing to restore an empty SQLite dump, the database was left untouched")
                        sys_exit(1)
                    # Replace the live contents atomically while preserving existing connections.
                    source.backup(live)
    else:
        url = make_url(db.database_uri)
        db_user = url.username or ""
        db_password = url.password or ""
        db_host = url.host or ""
        db_port = str(url.port) if url.port else ""
        db_database_name = url.database or ""
        db_query_args = url.query if hasattr(url, "query") else {}

        if database in ("mariadb", "mysql"):
            LOGGER.info("Restoring the MariaDB/MySQL database ...")

            restore_bin, mariadb_client = mysql_client_command("restore")
            mariadb_client, mysql8_client = mysql_client_info(restore_bin, mariadb_client)
            cmd = [restore_bin, "-h", db_host, "-u", db_user, db_database_name]
            if db_port:
                cmd.extend(["-P", db_port])

            cmd.extend(mysql_connection_args(db_query_args, mariadb_client, mysql8_client=mysql8_client))

            def import_dump(path: Path):
                with ZipFile(path) as archive:
                    return run(
                        cmd,
                        stdout=PIPE,
                        stderr=PIPE,
                        env={"PATH": getenv("PATH", ""), "PYTHONPATH": getenv("PYTHONPATH", ""), "MYSQL_PWD": db_password},
                        input=clearing_statements(db, database) + archive.read(path.with_suffix(".sql").name),
                    )

            command = "bwcli plugin backup restore"
            way_back = (
                f"`{command} <file>` with {rollback_file} (the database as it was before this restore) or {backup_file} (the backup asked for)"
                if rollback_file
                else f"`{command} {backup_file}`"
            )
            if rollback_file:
                # A killed process says nothing more, so the way back is announced before the first DROP.
                LOGGER.warning(f"MariaDB/MySQL cannot roll a restore back. If this command stops before it reports the outcome, run {way_back}")

            # True once the database is known to hold a whole dump.
            whole = False
            try:
                proc = import_dump(backup_file)
                whole = not proc.returncode
                if not whole and rollback_file:
                    # MySQL and MariaDB commit DDL even when a later statement fails.
                    LOGGER.warning(f"Import failed, restoring the pre-restore database from {rollback_file}")
                    recovery = import_dump(rollback_file)
                    whole = not recovery.returncode
                    if whole:
                        LOGGER.warning(f"The database is back as it was before this restore, from {rollback_file}")
                    else:
                        LOGGER.error(f"Recovery from {rollback_file} failed: {recovery.stderr.decode(errors='replace')}")
            finally:
                # Also reached by an exception or an interrupt, from either import or its clearing statements.
                if not whole:
                    LOGGER.error(f"The database was NOT put back and may be cleared or partly imported. Before starting BunkerWeb, run {way_back}")
        elif database == "postgresql":
            LOGGER.info("Restoring the PostgreSQL database ...")

            cmd = [
                "psql",
                "-h",
                db_host,
                "-U",
                db_user,
                db_database_name,
                "-v",
                "ON_ERROR_STOP=1",  # Stop immediately on error
                "--single-transaction",  # All-or-nothing restore
                "--no-psqlrc",  # Do not read user startup files
                "-X",  # Do not read ~/.psqlrc or ~/.pgpass implicitly
            ]
            if db_port:
                cmd.extend(["-p", db_port])

            # Apply additional arguments from query parameters
            pg_env = {"PGPASSWORD": db_password}
            for key, value in db_query_args.items():
                if key == "sslmode":
                    pg_env["PGSSLMODE"] = value
                elif key == "sslrootcert":
                    pg_env["PGSSLROOTCERT"] = value

            with ZipFile(backup_file, "r") as zipf:
                sql_name = backup_file.with_suffix(".sql").name
                sql_data = zipf.read(sql_name)

                # Sanitize dump for cross-version compatibility:
                # - Remove SET directives unknown to older servers (e.g., transaction_timeout)
                sql_text = sql_data.decode("utf-8", errors="ignore")
                set_blacklist = re.compile(r"^\s*SET\s+(transaction_timeout|idle_session_timeout)\s*=.*;\s*$", re.IGNORECASE)
                sanitized_lines = [line for line in sql_text.splitlines(True) if not set_blacklist.match(line)]
                sanitized_sql = "".join(sanitized_lines).encode()

                # Stabilize restore by setting safe defaults before feeding dump
                # Avoid superuser-only settings to preserve compatibility
                preamble = (
                    "SET client_min_messages = WARNING;\n"
                    "SET statement_timeout = 0;\n"
                    "SET lock_timeout = '5s';\n"
                    "SET idle_in_transaction_session_timeout = '5min';\n"
                    "SET client_encoding = 'UTF8';\n"
                    "SET standard_conforming_strings = on;\n"
                    "SET search_path = public, pg_catalog;\n"
                ).encode()
                input_bytes = preamble + clearing_statements(db, database) + sanitized_sql

                proc = run(
                    cmd,
                    stdout=PIPE,
                    stderr=PIPE,
                    input=input_bytes,
                    env={"PATH": getenv("PATH", ""), "PYTHONPATH": getenv("PYTHONPATH", "")} | pg_env,
                )
    if proc.returncode != 0:
        LOGGER.error(f"Failed to restore the database: {proc.stderr.decode(errors='replace')}")
        sys_exit(1)

    err = db.checked_changes(plugins_changes="all", value=True)
    if err:
        if not inspect(db.sql_engine).get_table_names():
            LOGGER.error(f"The database holds no table after the restore, so it was not restored: {err}")
            sys_exit(1)
        LOGGER.error(f"Error while applying changes to the database: {err}, you may need to reload the application")

    LOGGER.info(f"💾 Database restored successfully from {backup_file}")
    return db

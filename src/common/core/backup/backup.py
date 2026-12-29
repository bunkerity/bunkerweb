#!/usr/bin/env python3

from contextlib import closing
from datetime import datetime
import re
from json import dumps, loads
from os import fchmod, fdopen, getenv, open as os_open, O_CREAT, O_TRUNC, O_WRONLY
from os.path import join, sep
from pathlib import Path
from subprocess import PIPE, check_output, run
from shutil import copyfileobj, which
from sqlite3 import connect as sqlite_connect
from sys import exit as sys_exit, path as sys_path
from tempfile import TemporaryDirectory, TemporaryFile
from typing import Literal
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile
from zlib import error as zlib_error

for deps_path in [join(sep, "usr", "share", "bunkerweb", *paths) for paths in (("deps", "python"), ("utils",), ("db",))]:
    if deps_path not in sys_path:
        sys_path.append(deps_path)

from sqlalchemy import inspect
from sqlalchemy.engine.url import make_url

from common_utils import acquire_db_lock as _acquire_db_lock, bytes_hash, DatabaseLockBusy, release_db_lock  # type: ignore  # noqa: F401
from Database import Database  # type: ignore
from logger import getLogger  # type: ignore
from model import Base  # type: ignore

LOGGER = getLogger("BACKUP")

BACKUP_DIR = Path(getenv("BACKUP_DIRECTORY", "/var/lib/bunkerweb/backups"))
# Write probes (Database.py) create and drop test_<uuid4 hex>; they are not user data and can vanish or linger mid-dump
TEST_TABLE_PATTERN = re.compile(r"test_[0-9a-f]{32}")
# The same shape as a psql pattern, so a user table with a 32-character name after "test_" is still dumped
POSTGRESQL_TEST_TABLE_PATTERN = "test_" + "[0-9a-f]" * 32
DUMP_ATTEMPTS = 5
DB_LOCK_FILE = Path(sep, "var", "lib", "bunkerweb", "db.lock")


def mysql_client_command(operation: Literal["dump", "restore"]) -> tuple[str, bool]:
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
    """Acquire the database lock (fcntl.flock, real mutual exclusion) to prevent concurrent
    access to the database. Returns a handle to pass to release_db_lock(). Raises
    DatabaseLockBusy if the lock is still held by another process after `timeout` seconds.
    """
    return _acquire_db_lock(DB_LOCK_FILE, timeout=timeout)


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

            # sqlite3 .dump takes no exclusion and a table list drops indexes, views, triggers and sequences:
            # dump a consistent snapshot of the whole database after removing the write probes from it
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
                    # Name the tables and views to dump: a write probe listed by the server can be dropped before the dump reads it.
                    # Triggers, and routines and events where requested below, are still dumped with them.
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

                if database == "mariadb":
                    cmd.append("--routines")  # Include stored procedures and functions (MariaDB only, mariadb-dump sends MariaDB-only queries to MySQL)

                if mysql8_client:
                    cmd.extend(
                        [
                            "--column-statistics=0",  # MariaDB has no information_schema.COLUMN_STATISTICS.
                            "--set-gtid-purged=OFF",  # Avoid FLUSH privileges and global GTID statements for a database-only backup.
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
                        f"--exclude-table={POSTGRESQL_TEST_TABLE_PATTERN}",  # Skip the write probes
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

        # A write probe dropped between the table listing and its dump is the only transient failure worth retrying
        stderr = proc.stderr.decode(errors="replace") if proc.stderr else ""
        if attempt == DUMP_ATTEMPTS or not TEST_TABLE_PATTERN.search(stderr):
            LOGGER.error(f"Failed to dump the database: {stderr}")
            sys_exit(1)

    # The dump holds the whole database: create the archive 0600 so it is never readable, even briefly
    fd = os_open(backup_file, O_WRONLY | O_CREAT | O_TRUNC, 0o600)
    with fdopen(fd, "wb") as archive:
        fchmod(fd, 0o600)  # an archive that already existed keeps its old mode otherwise
        with ZipFile(archive, "w", compression=ZIP_DEFLATED) as zipf:
            zipf.writestr(backup_file.with_suffix(".sql").name, proc.stdout)

    LOGGER.info(f"💾 Backup {backup_file.name} created successfully in {backup_dir}")
    return db, backup_file


def check_backup_engine(backup_file: Path, database: str) -> str:
    """Return why the archive cannot be restored into `database`, or an empty string when it can.

    A dump is only valid for the engine that wrote it (backup-<engine>-<date>.zip holding backup-<engine>-<date>.sql),
    and this must be known before the tables are dropped.
    """
    stem = backup_file.stem.split("-")
    source = stem[1] if len(stem) > 2 and stem[0] == "backup" else ""
    if source != database:
        return f"it was taken from {source or 'an unknown'} database engine, not {database}"

    sql_name = backup_file.with_suffix(".sql").name
    try:
        with ZipFile(backup_file, "r") as zipf:
            if sql_name not in zipf.namelist():
                return f"it does not contain {sql_name}"
            # Reads every member: a damaged payload must be found before the tables are dropped
            corrupted = zipf.testzip()
            if corrupted:
                return f"its member {corrupted} is corrupted"
    except (BadZipFile, OSError, EOFError, zlib_error) as e:
        return f"it cannot be read: {e}"
    return ""


def restore_database(backup_file: Path, db: Database = None, *, rollback_file: Path = None) -> Database:
    """Restore the database from a backup."""
    db = db or Database(LOGGER)
    database_url = make_url(db.database_uri)
    database: Literal["sqlite", "mariadb", "mysql", "postgresql", "oracle"] = database_url.drivername.split("+")[0]

    refusal = check_backup_engine(backup_file, database)
    if refusal:
        LOGGER.error(f"Refusing to restore {backup_file}, {refusal}. The database was left untouched")
        sys_exit(1)

    if database == "sqlite":
        LOGGER.info("Restoring the SQLite database ...")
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
                        LOGGER.error("Refusing to restore an empty SQLite dump")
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
                        input=archive.read(path.with_suffix(".sql").name),
                    )

            proc = import_dump(backup_file)
            if proc.returncode and rollback_file:
                # MySQL and MariaDB commit DDL even when a later statement fails.
                LOGGER.warning(f"Import failed, restoring the pre-restore database from {rollback_file}")
                recovery = import_dump(rollback_file)
                if recovery.returncode:
                    LOGGER.error(f"Recovery from {rollback_file} failed: {recovery.stderr.decode(errors='replace')}")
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
                input_bytes = preamble + sanitized_sql

                proc = run(
                    cmd,
                    stdout=PIPE,
                    stderr=PIPE,
                    input=input_bytes,
                    env={"PATH": getenv("PATH", ""), "PYTHONPATH": getenv("PYTHONPATH", "")} | pg_env,
                )
        elif database == "oracle":
            LOGGER.warning("Restoring a database backup for Oracle is not supported")
            return db

    if proc.returncode != 0:
        LOGGER.error(f"Failed to restore the database: {proc.stderr.decode(errors='replace')}")
        sys_exit(1)

    err = db.checked_changes(plugins_changes="all", value=True)
    if err:
        LOGGER.error(f"Error while applying changes to the database: {err}, you may need to reload the application")

    LOGGER.info(f"💾 Database restored successfully from {backup_file}")
    return db

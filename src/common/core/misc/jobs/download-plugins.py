#!/usr/bin/env python3

from contextlib import suppress
from io import BytesIO
from mimetypes import guess_type
from os import getenv, sep
from os.path import join
from pathlib import Path
from re import compile as re_compile
from stat import S_IRGRP, S_IRUSR, S_IWUSR, S_IXGRP, S_IXUSR
from sys import exit as sys_exit, path as sys_path
from traceback import format_exc
from uuid import uuid4
from json import JSONDecodeError, load as json_load, loads
from shutil import copytree, rmtree
from tarfile import TarError, open as tar_open
from zipfile import BadZipFile, ZipFile

for deps_path in [
    join(sep, "usr", "share", "bunkerweb", *paths)
    for paths in (
        ("deps", "python"),
        ("utils",),
        ("api",),
        ("db",),
    )
]:
    if deps_path not in sys_path:
        sys_path.append(deps_path)

from magic import Magic

from common_utils import bytes_hash, create_plugin_tar_gz, safe_tar_extractall, safe_zip_extractall  # type: ignore
from Database import Database  # type: ignore
from logger import getLogger  # type: ignore
from url_download import download, split_pin  # type: ignore

EXTERNAL_PLUGINS_DIR = Path(sep, "etc", "bunkerweb", "plugins")
TMP_DIR = Path(sep, "var", "tmp", "bunkerweb", "plugins")
LOGGER = getLogger("DOWNLOAD-EXTERNAL-PLUGINS")
# One URL's download, whatever it holds. The web UI's upload limit (UI_MAX_CONTENT_LENGTH) defaults
# to the same 50 MiB, so an archive that installs through one path installs through the other.
PLUGIN_DOWNLOAD_MAX = 50 * 1024 * 1024
# The id names a directory under EXTERNAL_PLUGINS_DIR and comes from an archive: one path component, no leading dot.
SAFE_PLUGIN_ID = re_compile(r"[\w-][\w.-]{0,63}")
status = 0


def _set_plugin_permissions(plugin_path: Path) -> None:
    # Add u+x permissions to executable files
    desired_perms = S_IRUSR | S_IWUSR | S_IXUSR | S_IRGRP | S_IXGRP  # 0o750
    for subdir, pattern in (
        ("jobs", "*"),
        ("bwcli", "*"),
        ("ui", "*.py"),
    ):
        for executable_file in plugin_path.joinpath(subdir).rglob(pattern):
            if executable_file.stat().st_mode & 0o777 != desired_perms:
                executable_file.chmod(desired_perms)


def _plugin_checksum_matches_database(plugin_path: Path, checksum: str) -> bool:
    try:
        plugin_content = create_plugin_tar_gz(plugin_path, arc_root=plugin_path.name)
        return bytes_hash(plugin_content, algorithm="sha256") == checksum
    except BaseException as e:
        LOGGER.debug(format_exc())
        LOGGER.warning(f"Could not verify plugin {plugin_path.name} integrity before skipping reinstall: {e}")
        return False


def _cleanup_stale_plugin_dirs() -> None:
    """Sweep leftovers from an interrupted install -- but never throw away the last good copy.

    `_install_plugin_atomically` renames the live directory to `.<id>.bak-<uuid>` and only then
    renames the new one into its place. A process killed between those two renames leaves NO
    live directory at all, with the previous version surviving solely as that backup. Deleting
    it unconditionally (which is what this used to do) destroyed the only local copy: the DB row
    still claimed the plugin was installed, and if the re-download then failed the plugin simply
    vanished until the scheduler rebuilt it from the stored tarball.

    So a backup is promoted back when its live directory is missing, and only deleted once the
    live one is present. `.tmp-` dirs are always removed -- a half-finished copy of the NEW
    version is never worth keeping.
    """
    for stale_dir in EXTERNAL_PLUGINS_DIR.glob(".*.bak-*"):
        if not stale_dir.is_dir():
            continue
        plugin_id = stale_dir.name[1:].rsplit(".bak-", 1)[0]
        live_dir = EXTERNAL_PLUGINS_DIR.joinpath(plugin_id)
        if plugin_id and not live_dir.exists():
            LOGGER.warning(f"Plugin {plugin_id} is missing but a backup from an interrupted install survives, restoring it ...")
            try:
                stale_dir.rename(live_dir)
            except OSError as e:
                # Leave it on disk. It is the only copy, so an unremovable backup is a far
                # better outcome than a deleted one.
                LOGGER.error(f"Could not restore plugin {plugin_id} from {stale_dir}, leaving it in place: {e}")
            continue

        LOGGER.warning(f"Found stale plugin directory {stale_dir}, cleaning it up ...")
        rmtree(stale_dir, ignore_errors=True)

    for stale_dir in EXTERNAL_PLUGINS_DIR.glob(".*.tmp-*"):
        if stale_dir.is_dir():
            LOGGER.warning(f"Found stale plugin directory {stale_dir}, cleaning it up ...")
            rmtree(stale_dir, ignore_errors=True)


def _install_plugin_atomically(plugin_path: Path, new_plugin_path: Path) -> None:
    tmp_plugin_path = new_plugin_path.parent.joinpath(f".{new_plugin_path.name}.tmp-{uuid4()}")
    backup_plugin_path = new_plugin_path.parent.joinpath(f".{new_plugin_path.name}.bak-{uuid4()}")
    replaced_existing = False

    try:
        copytree(plugin_path, tmp_plugin_path)
        _set_plugin_permissions(tmp_plugin_path)

        if new_plugin_path.is_dir():
            new_plugin_path.rename(backup_plugin_path)
            replaced_existing = True

        tmp_plugin_path.rename(new_plugin_path)
    except BaseException:
        rmtree(tmp_plugin_path, ignore_errors=True)

        if replaced_existing and backup_plugin_path.is_dir() and not new_plugin_path.exists():
            with suppress(OSError):
                backup_plugin_path.rename(new_plugin_path)
        raise
    finally:
        if backup_plugin_path.is_dir() and new_plugin_path.exists():
            rmtree(backup_plugin_path, ignore_errors=True)


def install_plugin(plugin_path: Path, db) -> bool:
    plugin_file = plugin_path.joinpath("plugin.json")

    if not plugin_file.is_file():
        LOGGER.error(f"Skipping installation of plugin {plugin_path.name} (plugin.json not found)")
        return False

    # Load plugin.json
    try:
        metadata = loads(plugin_file.read_text(encoding="utf-8"))
    except JSONDecodeError as e:
        LOGGER.debug(format_exc())
        LOGGER.error(f"Skipping installation of plugin {plugin_path.name} (plugin.json is not valid) :\n{e}")
        return False

    if not isinstance(metadata.get("id"), str) or not SAFE_PLUGIN_ID.fullmatch(metadata["id"]):
        LOGGER.error(f"Skipping installation of plugin {plugin_path.name} (its id {metadata.get('id')!r} is not a valid plugin id)")
        return False

    new_plugin_path = EXTERNAL_PLUGINS_DIR.joinpath(metadata["id"])

    # Don't go further if plugin is already installed
    if new_plugin_path.is_dir():
        old_version = None
        old_checksum = ""
        old_method = ""

        for plugin in db.get_plugins(_type="external"):
            if plugin["id"] == metadata["id"]:
                old_version = plugin["version"]
                old_checksum = plugin.get("checksum", "")
                old_method = plugin.get("method", "")
                break

        if old_version == metadata["version"]:
            # "scheduler" is how an earlier version labelled the plugins this job installed.
            if old_method not in ("scheduler", "download"):
                LOGGER.warning(
                    f"Skipping installation of plugin {metadata['id']} (version {metadata['version']} already installed by method {old_method or 'unknown'})"
                )
                return False

            if old_checksum and _plugin_checksum_matches_database(new_plugin_path, old_checksum):
                LOGGER.warning(f"Skipping installation of plugin {metadata['id']} (version {metadata['version']} already installed)")
                return False

            LOGGER.warning(f"Detected an integrity mismatch for plugin {metadata['id']}, reinstalling it...")
        elif old_version != metadata["version"]:
            LOGGER.warning(
                f"Plugin {metadata['id']} is already installed but version {metadata['version']} is different from database ({old_version}), updating it..."
            )

    _install_plugin_atomically(plugin_path, new_plugin_path)
    LOGGER.info(f"✅ Plugin {metadata['id']} (version {metadata['version']}) installed successfully!")
    return True


def _plugin_row(plugin_path: Path) -> dict:
    """The ``update_external_plugins`` entry for an installed plugin directory, labelled as this job's."""
    plugin_content = create_plugin_tar_gz(plugin_path, arc_root=plugin_path.name)

    with plugin_path.joinpath("plugin.json").open("r", encoding="utf-8") as f:
        plugin_data = json_load(f)

    plugin_data.update(
        {
            "type": "external",
            "page": plugin_path.joinpath("ui").is_dir(),
            "method": "download",
            "data": plugin_content.getvalue(),
            "checksum": bytes_hash(plugin_content, algorithm="sha256"),
        }
    )
    return plugin_data


def _prune_removed_plugins(db, seen_ids: set, *, allowed: bool) -> int:
    """Uninstall the plugins this job installed whose URL is no longer in ``EXTERNAL_PLUGIN_URLS``.

    Only rows the job itself labelled (type ``external`` AND method ``download``) are candidates, so a
    hand-mounted ("manual"), UI-uploaded ("ui") or legacy ("scheduler") plugin is never touched; the
    deletion is filtered on that method as well. With ``allowed`` false (a URL could not be read) the
    candidates are only reported. Returns the number of plugins removed, or -1 when one could not be.
    """
    candidates = [
        plugin["id"]
        for plugin in db.get_plugins(_type="external", with_settings=False)
        if plugin["type"] == "external" and plugin["method"] == "download" and plugin["id"] not in seen_ids
    ]
    if candidates and not allowed:
        LOGGER.warning(
            f"Plugin(s) {', '.join(candidates)} are not in EXTERNAL_PLUGIN_URLS anymore but are not removed: "
            "a URL could not be read this run, so which plugins it carries is unknown. Fix the URL, or remove the plugin from the web UI."
        )
        return 0

    removed = 0
    failed = False
    for plugin_id in candidates:
        err = db.delete_plugin(plugin_id, "download")
        if err:
            LOGGER.error(f"Couldn't remove plugin {plugin_id}, its URL is no longer in EXTERNAL_PLUGIN_URLS: {err}")
            failed = True
            continue

        if SAFE_PLUGIN_ID.fullmatch(plugin_id):
            rmtree(EXTERNAL_PLUGINS_DIR.joinpath(plugin_id), ignore_errors=True)
        LOGGER.info(f"Plugin {plugin_id} was removed: it was installed from an URL that is no longer in EXTERNAL_PLUGIN_URLS")
        removed += 1
    return -1 if failed else removed


try:
    _cleanup_stale_plugin_dirs()

    plugin_urls = getenv("EXTERNAL_PLUGIN_URLS", "").strip()
    if not plugin_urls:
        LOGGER.info("No external plugins to download")

    db = Database(LOGGER, sqlalchemy_string=getenv("DATABASE_URI"))
    plugin_nbr = 0
    # Every plugin id found in an archive downloaded by this run, installed now or already there.
    seen_ids = set()
    # False when an archive could not be read as a list of plugins: what it carried is then unknown.
    archives_readable = True

    # Loop on URLs
    if plugin_urls:
        LOGGER.info(f"Downloading external plugins from {plugin_urls}...")
    for plugin_url in plugin_urls.split():
        with BytesIO() as content:
            # Download Plugin file
            try:
                if plugin_url.startswith("http://"):
                    LOGGER.warning(
                        f"Downloading {plugin_url} over plain http://, where the archive can be altered in transit. "
                        "Use https:// or a file:/// path, or pin it with #sha256=<digest>: plain http will be refused in BunkerWeb 1.7.0."
                    )
                # Capped, and checked against the URL's #sha256= pin when it carries one.
                content.write(download(plugin_url, max_bytes=PLUGIN_DOWNLOAD_MAX, allow_http=True))
                content.seek(0)
                # The pin is not part of the file name the type detection below falls back to.
                plugin_url = split_pin(plugin_url)[0]
            except BaseException as e:
                LOGGER.debug(format_exc())
                LOGGER.error(f"Exception while downloading plugin(s) from {plugin_url} :\n{e}")
                status = 2
                continue

            # Extract it to tmp folder
            temp_dir = TMP_DIR.joinpath(str(uuid4()))
            try:
                temp_dir.mkdir(parents=True, exist_ok=True)

                # Detect file type
                file_type = Magic(mime=True).from_buffer(content.getvalue())
                LOGGER.debug(f"Detected file type: {file_type}")

                # Fallback to file extension detection
                if file_type == "application/octet-stream":
                    file_type = guess_type(plugin_url)[0] or "application/octet-stream"
                    LOGGER.debug(f"Guessed file type from URL: {file_type}")

                content.seek(0)

                # Handle ZIP files
                if file_type == "application/zip" or plugin_url.endswith(".zip"):
                    try:
                        with ZipFile(content) as zf:
                            safe_zip_extractall(zf, temp_dir)
                        LOGGER.info(f"Successfully extracted ZIP file to {temp_dir}")
                    except BadZipFile as e:
                        LOGGER.debug(format_exc())
                        LOGGER.error(f"Invalid ZIP file: {e}")
                        status = 2
                        continue

                # Handle TAR files (all compression types)
                elif file_type.startswith("application/x-tar") or plugin_url.endswith((".tar", ".tar.gz", ".tgz", ".tar.bz2", ".tbz2", ".tar.xz", ".txz")):
                    try:
                        # Detect the appropriate tar mode
                        tar_mode = "r"
                        if plugin_url.endswith(".gz") or file_type == "application/gzip":
                            tar_mode = "r:gz"
                        elif plugin_url.endswith(".bz2"):
                            tar_mode = "r:bz2"
                        elif plugin_url.endswith(".xz"):
                            tar_mode = "r:xz"

                        with tar_open(fileobj=content, mode=tar_mode) as tar:
                            safe_tar_extractall(tar, temp_dir)
                        LOGGER.info(f"Successfully extracted TAR file to {temp_dir}")
                    except TarError as e:
                        LOGGER.debug(format_exc())
                        LOGGER.error(f"Invalid TAR file: {e}")
                        status = 2
                        continue

                else:
                    LOGGER.error(f"Unknown file type for {plugin_url}, either ZIP or TAR is supported, skipping...")
                    status = 2
                    continue

            except BaseException as e:
                LOGGER.debug(format_exc())
                LOGGER.error(f"Exception while decompressing plugin(s) from {plugin_url}:\n{e}")
                status = 2
                continue

        # Install plugins
        try:
            found = list(temp_dir.rglob("**/plugin.json"))
            if not found:
                LOGGER.warning(f"No plugin.json found in {plugin_url}")
                archives_readable = False
            for plugin_path in found:
                try:
                    plugin_id = loads(plugin_path.read_text(encoding="utf-8"))["id"]
                    if not isinstance(plugin_id, str) or not SAFE_PLUGIN_ID.fullmatch(plugin_id):
                        raise ValueError(plugin_id)
                    seen_ids.add(plugin_id)
                except (OSError, ValueError, KeyError, TypeError):
                    archives_readable = False
                try:
                    if install_plugin(plugin_path.parent, db):
                        plugin_nbr += 1
                except FileExistsError:
                    LOGGER.warning(f"Skipping installation of plugin {plugin_path.parent.name} (already installed)")
        except BaseException as e:
            LOGGER.debug(format_exc())
            LOGGER.error(f"Exception while installing plugin(s) from {plugin_url} :\n{e}")
            status = 2

    if plugin_nbr:
        for plugin_path in EXTERNAL_PLUGINS_DIR.glob("*"):
            if not plugin_path.joinpath("plugin.json").is_file():
                LOGGER.warning(f"Plugin {plugin_path.name} is not valid, deleting it...")
                rmtree(plugin_path, ignore_errors=True)

    # Record what this run fetched, and nothing else: a plugin someone else installed ("manual", "ui") is not ours to
    # write, and the ones nobody fetched are left to the scheduler's scan. When nothing was installed only the plugins
    # that still need their label ("scheduler" rows from before the "download" method existed) or their row are synced.
    stored = {plugin["id"]: plugin["method"] for plugin in db.get_plugins(_type="external", with_settings=False) if plugin["type"] == "external"}
    external_plugins = [
        _plugin_row(EXTERNAL_PLUGINS_DIR.joinpath(plugin_id))
        for plugin_id in sorted(seen_ids)
        if stored.get(plugin_id, "scheduler") in ("scheduler", "download")
        and (plugin_nbr or stored.get(plugin_id) != "download")
        and EXTERNAL_PLUGINS_DIR.joinpath(plugin_id, "plugin.json").is_file()
    ]

    if external_plugins:
        # Not delete_missing: the rows to remove are chosen below, by method, not by absence from this list.
        err = db.update_external_plugins(external_plugins, delete_missing=False, per_plugin_commit=False)

        if err:
            LOGGER.error(f"Couldn't update external plugins to database: {err}")
            status = 2

    # An URL that failed, or an archive that held no readable plugin, says nothing about which plugins its URL carries.
    pruned = _prune_removed_plugins(db, seen_ids, allowed=status != 2 and archives_readable)
    if pruned < 0:
        status = 2
        pruned = 0

    if not (plugin_nbr or external_plugins or pruned):
        LOGGER.info("No external plugins to update to database")
        # `status`, not 0: a URL that failed above must still fail the job when nothing else installed.
        sys_exit(status)

    # A failed run (2) never claims the plugins were installed: the files are on disk but a URL, the database or a removal failed.
    if status == 2:
        sys_exit(status)

    status = max(status, 1)
    LOGGER.info("External plugins downloaded and installed")

except SystemExit as e:
    status = e.code
except BaseException as e:
    status = 2
    LOGGER.debug(format_exc())
    LOGGER.error(f"Exception while running download-plugins.py :\n{e}")

rmtree(TMP_DIR, ignore_errors=True)

sys_exit(status)

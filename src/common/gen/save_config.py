#!/usr/bin/env python3

from argparse import ArgumentParser
from os import R_OK, X_OK, access, environ, getenv, sep
from os.path import join
from pathlib import Path
from re import compile as re_compile, sub as re_sub
from urllib.parse import urlsplit
from sys import exit as sys_exit, path as sys_path
from traceback import format_exc

for deps_path in [join(sep, "usr", "share", "bunkerweb", *paths) for paths in (("deps", "python"), ("utils",), ("api",), ("db",))]:
    if deps_path not in sys_path:
        sys_path.append(deps_path)

from common_utils import get_integration, get_version  # type: ignore
from env_file import parse_env_file  # type: ignore
from logger import getLogger  # type: ignore
from Database import Database  # type: ignore
from Configurator import Configurator
from API import API  # type: ignore

CUSTOM_CONF_RX = re_compile(
    r"^(?P<service>(?:[0-9a-z\.-]+|(?:[0-9a-f]{0,4}:){2,7}[0-9a-f]{0,4})?)_?CUSTOM_CONF_(?P<type>HTTP|SERVER_STREAM|STREAM|DEFAULT_SERVER_HTTP|SERVER_HTTP|MODSEC_CRS|MODSEC|CRS_PLUGINS_BEFORE|CRS_PLUGINS_AFTER)_(?P<name>.+)$"
)
LOGGER = getLogger("GENERATOR.SAVE_CONFIG")
ALEMBIC_PATH = Path(__file__).resolve().parents[1].joinpath("db", "alembic")


def migration_pending(stored_version: str, installed_version: str, database: str) -> bool:
    """Whether the database schema still has to be migrated to the installed version.

    The migration is the only thing allowed to move bw_metadata.version forward: each revision writes its own
    version. A save_config.py launched after the package files were swapped (by a scheduler that is still the old
    one, so no migration ran) reads the new VERSION, and stamping it on the old schema makes the next scheduler
    start skip the migration and crash on the missing columns. The lookup mirrors the entrypoint: a release
    without a revision of its own has no schema change to wait for.
    """
    if stored_version == installed_version:
        return False
    normalized = re_sub(r"[.~-]", "_", installed_version)
    return any(ALEMBIC_PATH.joinpath(f"{database}_versions").glob(f"*_upgrade_to_version_{normalized}.py"))


if __name__ == "__main__":
    config_saved = False

    try:
        # Parse arguments
        parser = ArgumentParser(description="BunkerWeb config saver")
        parser.add_argument("--settings", default=join(sep, "usr", "share", "bunkerweb", "settings.json"), type=str, help="file containing the main settings")
        parser.add_argument("--core", default=join(sep, "usr", "share", "bunkerweb", "core"), type=str, help="directory containing the core plugins")
        parser.add_argument("--plugins", default=join(sep, "etc", "bunkerweb", "plugins"), type=str, help="directory containing the external plugins")
        parser.add_argument("--pro-plugins", default=join(sep, "etc", "bunkerweb", "pro", "plugins"), type=str, help="directory containing the pro plugins")
        parser.add_argument("--variables", type=str, help="path to the file containing environment variables")
        parser.add_argument("--init", action="store_true", help="Only initialize the database")
        parser.add_argument("--method", default="scheduler", type=str, help="The method that is used to save the config")
        parser.add_argument("--no-check-changes", action="store_true", help="Set the changes to checked in the database")
        parser.add_argument("--first-run", action="store_true", help="Set the first run flag")
        args = parser.parse_args()

        settings_path = Path(args.settings)
        core_path = Path(args.core)
        plugins_path = Path(args.plugins)
        pro_plugins_path = Path(args.pro_plugins)

        LOGGER.info("Save config started ...")
        LOGGER.info(f"Settings : {settings_path}")
        LOGGER.info(f"Core : {core_path}")
        LOGGER.info(f"Plugins : {plugins_path}")
        LOGGER.info(f"Pro plugins : {pro_plugins_path}")
        LOGGER.info(f"Init : {args.init}")

        integration = get_integration()

        if args.init:
            LOGGER.info(f"Detected {integration} integration")

        external_plugins = args.plugins
        pro_plugins = args.pro_plugins

        dotenv_env = {}
        if args.variables:
            variables_path = Path(args.variables)
            LOGGER.info(f"Variables : {variables_path}")
            dotenv_env = parse_env_file(variables_path)

        # Check existences and permissions
        LOGGER.info("Checking arguments ...")
        files = [settings_path] + ([variables_path] if args.variables else [])
        paths_rx = [core_path, plugins_path, pro_plugins_path]
        for file in files:
            if not file.is_file():
                LOGGER.error(f"Missing file : {file}")
                sys_exit(1)
            if not access(file, R_OK):
                LOGGER.error(f"Can't read file : {file}")
                sys_exit(1)
        for path in paths_rx:
            if not path.is_dir():
                LOGGER.error(f"Missing directory : {path}")
                sys_exit(1)
            if not access(path, R_OK | X_OK):
                LOGGER.error(f"Missing RX rights on directory : {path}")
                sys_exit(1)

        # Compute the config
        LOGGER.info("Computing config ...")
        config = Configurator(
            settings_path.as_posix(),
            core_path.as_posix(),
            external_plugins,
            pro_plugins,
            variables_path.as_posix() if args.variables else environ.copy(),
            LOGGER,
        )

        custom_confs = []
        for k, v in environ.items():
            if CUSTOM_CONF_RX.match(k):
                custom_conf = CUSTOM_CONF_RX.search(k)
                if not custom_conf:
                    continue
                custom_confs.append(
                    {
                        "value": f"# CREATED BY ENV\n{v}",
                        "exploded": (
                            custom_conf.group("service"),
                            custom_conf.group("type"),
                            custom_conf.group("name").replace(".conf", ""),
                        ),
                        "is_draft": False,
                    }
                )
                LOGGER.info(
                    f"Found custom conf env var {'for service ' + custom_conf.group('service') if custom_conf.group('service') else 'without service'} with type {custom_conf.group('type')} and name {custom_conf.group('name')}"
                )
                continue

        db = Database(LOGGER, sqlalchemy_string=dotenv_env.get("DATABASE_URI", getenv("DATABASE_URI", None)))

        db_metadata = db.get_metadata()
        db_initialized = not isinstance(db_metadata, str) and db_metadata["is_initialized"]

        installed_version = get_version()
        if db_initialized and migration_pending(db_metadata["version"], installed_version, db.database_uri.split(":")[0].split("+")[0]):
            LOGGER.error(
                f"The database is at version {db_metadata['version']} but version {installed_version} is installed: "
                "the migration has not run, refusing to touch it. Restart the scheduler so that it migrates the database first."
            )
            sys_exit(1)

        if not db_initialized:
            LOGGER.info("Database not initialized, initializing ...")
            ret, err = db.init_tables([config.get_settings(), config.get_plugins("core"), config.get_plugins("external"), config.get_plugins("pro")])

            # Initialize database tables
            if err:
                LOGGER.error(f"Exception while initializing database : {err}")
                sys_exit(1)
            elif not ret:
                LOGGER.info("Database tables are already initialized, skipping creation ...")
            else:
                LOGGER.info("Database tables initialized")
        else:
            LOGGER.info("Database is already initialized, checking for changes ...")

            ret, err = db.init_tables([config.get_settings(), config.get_plugins("core"), config.get_plugins("external"), config.get_plugins("pro")])

            if not ret and err:
                LOGGER.error(f"Exception while checking database tables : {err}")
                sys_exit(1)
            elif not ret:
                LOGGER.info("Database tables didn't change, skipping update ...")
            else:
                LOGGER.info("Database tables successfully updated")

        err = db.initialize_db(version=installed_version, integration=integration)

        if err:
            LOGGER.error(f"Can't {'initialize' if not db_initialized else 'update'} database metadata : {err}")
            sys_exit(1)
        else:
            LOGGER.info("Database metadata successfully " + ("initialized" if not db_initialized else "updated"))

        if args.init:
            sys_exit(0)

        settings = config.get_config(db, first_run=args.first_run)

        # Parse BunkerWeb instances from environment using centralized endpoint builder
        apis = []
        hostnames = set()
        for bw_instance in settings.get("BUNKERWEB_INSTANCES", "").split():
            try:
                endpoint = API.build_endpoint(
                    bw_instance,
                    port=settings.get("API_HTTP_PORT"),
                    listen_https=(settings.get("API_LISTEN_HTTPS", "no") or "no").lower() == "yes",
                    https_port=settings.get("API_HTTPS_PORT"),
                )
            except ValueError as e:
                LOGGER.warning(f"Invalid BunkerWeb instance {bw_instance}: {e}, skipping it")
                continue
            hostname = urlsplit(endpoint).hostname
            if hostname in hostnames:
                LOGGER.warning(f"Duplicate BunkerWeb instance hostname {hostname}, skipping it")
                continue
            hostnames.add(hostname)
            apis.append(API(endpoint, host=settings.get("API_SERVER_NAME", "bwapi")))

        changes = []
        changed_plugins = set()
        # A scheduler that replays its database snapshot names what the operator declared: the rest of the file is not.
        declared = getenv("SAVE_CONFIG_DECLARED_KEYS")
        explicit_keys = config.explicit_keys if declared is None else config.explicit_keys & set(declared.split())
        err = db.save_config(settings, args.method, changed=False, explicit_keys=explicit_keys)

        if isinstance(err, str):
            LOGGER.error(f"Couldn't save config to database : {err}, config may not work as expected")
        else:
            config_saved = True
            changed_plugins = err
            changes.append("config")
            LOGGER.info("Config successfully saved to database")

        err1 = db.save_custom_configs(custom_confs, args.method, changed=False)

        if err1:
            LOGGER.warning(f"Couldn't save custom configs to database : {err1}, custom configs may not work as expected")
        else:
            changes.append("custom_configs")
            LOGGER.info("Custom configs successfully saved to database")

        err = db.update_instances([], method="manual", changed=False)
        if err:
            LOGGER.warning(f"Couldn't clear manual instances from database : {err}, instances may be incorrect")

        changes.append("instances")

        for api in apis:
            parsed = urlsplit(api.endpoint)
            hostname = parsed.hostname or "127.0.0.1"
            scheme = parsed.scheme
            listen_https = scheme == "https"
            http_port_default = settings.get("API_HTTP_PORT", getenv("API_HTTP_PORT", "5000"))
            https_port_default = settings.get("API_HTTPS_PORT", getenv("API_HTTPS_PORT", "5443"))
            if listen_https:
                http_port_val = http_port_default
                https_port_val = int(parsed.port or https_port_default)
            else:
                http_port_val = int(parsed.port or http_port_default)
                https_port_val = https_port_default

            err = db.add_instance(
                hostname,
                http_port_val,
                api.host,
                method="manual",
                changed=False,
                listen_https=listen_https,
                https_port=https_port_val,
            )

            if err:
                LOGGER.warning(err)
            else:
                LOGGER.info(f"Instance {hostname} successfully saved to database")

        if not args.no_check_changes:
            # update changes in db
            ret = db.checked_changes(changes, plugins_changes=changed_plugins, value=True)
            if ret:
                LOGGER.error(f"An error occurred when setting the changes to checked in the database : {ret}")
    except SystemExit as e:
        sys_exit(e.code)
    except:
        LOGGER.error(f"Exception while executing config saver : {format_exc()}")
        sys_exit(1)

    # A failed save leaves the caller running on defaults for every setting it sent. Exiting 0 here
    # made that indistinguishable from success: the scheduler's returncode check never fired and the
    # log ended on "successfully executed".
    if not config_saved:
        sys_exit(1)

    # We're done
    LOGGER.info("Config saver successfully executed !")

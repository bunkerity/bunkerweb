#!/usr/bin/env python3

from argparse import ArgumentParser
from os import R_OK, X_OK, access, environ, getenv, sep
from os.path import join
from pathlib import Path
from re import compile as re_compile, sub as re_sub
from urllib.parse import urlsplit
from sys import exit as sys_exit, path as sys_path
from traceback import format_exc
from typing import Optional, Tuple

for deps_path in [join(sep, "usr", "share", "bunkerweb", *paths) for paths in (("deps", "python"), ("utils",), ("api",), ("db",))]:
    if deps_path not in sys_path:
        sys_path.append(deps_path)

from common_utils import get_integration, get_version  # type: ignore
from custom_configs_validation import build_env_style_key_rx, validate as validate_custom_config  # type: ignore
from env_file import parse_env_file  # type: ignore
from logger import getLogger  # type: ignore
from Database import Database  # type: ignore
from db_methods.common import SAVE_REFUSAL_PREFIX  # type: ignore
from sqlalchemy import inspect, text
from sqlalchemy.engine import Engine
from Configurator import Configurator
from API import API  # type: ignore

# Built by the shared validator so this stays in lockstep with its twin in
# `src/ui/app/routes/utils.py` -- the two have already drifted once (see
# `custom_configs_validation.build_env_style_key_rx`'s docstring).
CUSTOM_CONF_RX = build_env_style_key_rx(with_service_prefix=True)
LOGGER = getLogger("GENERATOR.SAVE_CONFIG")
ALEMBIC_PATH = Path(__file__).resolve().parents[1].joinpath("db", "alembic")


def migration_pending(stored_version: str, installed_version: str, database: str) -> bool:
    """Keep an old scheduler from stamping new package files onto an unmigrated database."""
    if stored_version == installed_version:
        return False
    normalized = re_sub(r"[.~-]", "_", installed_version)
    return any(ALEMBIC_PATH.joinpath(f"{database}_versions").glob(f"*_upgrade_to_version_{normalized}.py"))


def read_stored_state(engine: Engine) -> Optional[Tuple[bool, str]]:
    """Return ``(is_initialized, version)`` from the raw ``bw_metadata`` row, or ``None`` when there is none.

    Deliberately not ``Database.get_metadata()``: that one reads through the current ORM model, and the
    ``bw_metadata`` table of the previous release lacks columns the model selects. The error is swallowed
    there and the defaults of a fresh install come back, so a database waiting for its migration looks empty.
    Only two columns that every release has are read. Any error is raised: it must never read as "no database".
    """
    with engine.connect() as conn:
        if not inspect(conn).has_table("bw_metadata"):
            return None
        row = conn.execute(text("SELECT is_initialized, version FROM bw_metadata WHERE id = 1")).first()
    return (bool(row[0]), str(row[1])) if row else None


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

        db = Database(LOGGER, sqlalchemy_string=dotenv_env.get("DATABASE_URI", getenv("DATABASE_URI", None)))
        try:
            stored_state = read_stored_state(db.sql_engine)
        except Exception as e:
            # Not knowing whether the database is initialized is not the same as an empty database:
            # init_tables on a populated one would create tables its migration is about to create.
            LOGGER.error(f"Can't read the database state, refusing to touch it: {e}")
            sys_exit(1)
        db_initialized, stored_version = stored_state or (False, "")
        installed_version = get_version()
        if db_initialized and migration_pending(stored_version, installed_version, db.database_uri.split(":")[0].split("+")[0]):
            LOGGER.error(
                f"The database is at version {stored_version} but version {installed_version} is installed: "
                "the migration has not run, refusing to touch it. Restart the scheduler so that it migrates the database first."
            )
            sys_exit(1)
        registered_plugin_ids = (
            {plugin["id"] for plugin_type in ("external", "pro") for plugin in db.get_plugins(_type=plugin_type, with_settings=False)}
            if db_initialized
            else set()
        )

        # Compute the config
        LOGGER.info("Computing config ...")
        config = Configurator(
            settings_path.as_posix(),
            core_path.as_posix(),
            external_plugins,
            pro_plugins,
            variables_path.as_posix() if args.variables else environ.copy(),
            LOGGER,
            registered_plugin_ids=registered_plugin_ids,
        )

        custom_confs = []
        for k, v in environ.items():
            if CUSTOM_CONF_RX.match(k):
                custom_conf = CUSTOM_CONF_RX.search(k)
                if not custom_conf:
                    continue
                conf_service = custom_conf.group("service")
                conf_type = custom_conf.group("type")
                conf_name = custom_conf.group("name").replace(".conf", "")
                custom_confs.append(
                    {
                        "value": f"# CREATED BY ENV\n{v}",
                        "exploded": (conf_service, conf_type, conf_name),
                        "is_draft": False,
                    }
                )
                LOGGER.info(
                    f"Found custom conf env var {'for service ' + conf_service if conf_service else 'without service'} with type {conf_type} and name {conf_name}"
                )
                # WARN-only: an env-only install must keep accepting exactly what it accepts
                # today (design AC 6). Refusing a name the unified regex would reject is the
                # 1.8 flip -- see followup-CC-2.md.
                result = validate_custom_config(conf_type, conf_name, v, service_id=conf_service or None, source="env")
                if result.warning:
                    LOGGER.warning(result.warning)
                continue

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

        # Parse BunkerWeb instances: the flat BUNKERWEB_INSTANCES list (all inherit the global
        # API config) plus grouped per-instance BUNKERWEB_INSTANCE_* settings (numeric suffix,
        # no suffix = group 0) that can override listen_https / ports / server_name / api_token / tls.
        instance_defs = []
        hostnames = set()

        def _register_instance(
            raw_host, *, listen_https=None, port=None, https_port=None, server_name=None, credential=None, tls_mode=None, tls_fingerprint=None
        ):
            eff_listen_https = (settings.get("API_LISTEN_HTTPS", "no") or "no").lower() == "yes" if listen_https is None else listen_https
            eff_port = port or settings.get("API_HTTP_PORT")
            eff_https_port = https_port or settings.get("API_HTTPS_PORT")
            try:
                endpoint = API.build_endpoint(raw_host, port=eff_port, listen_https=eff_listen_https, https_port=eff_https_port)
            except ValueError as e:
                LOGGER.warning(f"Invalid BunkerWeb instance {raw_host}: {e}, skipping it")
                return
            parsed = urlsplit(endpoint)
            hostname = parsed.hostname or "127.0.0.1"
            if hostname in hostnames:
                LOGGER.warning(f"Duplicate BunkerWeb instance hostname {hostname}, skipping it")
                return
            hostnames.add(hostname)
            is_https = parsed.scheme == "https"
            http_port_default = settings.get("API_HTTP_PORT", getenv("API_HTTP_PORT", "5000"))
            https_port_default = settings.get("API_HTTPS_PORT", getenv("API_HTTPS_PORT", "5443"))
            if is_https:
                http_port_val = int(eff_port or http_port_default)
                https_port_val = int(parsed.port or eff_https_port or https_port_default)
            else:
                http_port_val = int(parsed.port or eff_port or http_port_default)
                https_port_val = int(eff_https_port or https_port_default)
            instance_defs.append(
                {
                    "hostname": hostname,
                    "port": http_port_val,
                    "https_port": https_port_val,
                    "listen_https": is_https,
                    "server_name": server_name or settings.get("API_SERVER_NAME", "bwapi"),
                    "credential": credential or None,
                    "tls_mode": (tls_mode or "").strip().lower() or None,
                    "tls_fingerprint": (tls_fingerprint or "").strip() or None,
                }
            )

        # Grouped per-instance declarations first (their richer config wins on hostname dedup).
        # On Linux they are in the variables file, elsewhere the scheduler forwards them (build_cmd_env).
        declared_env = environ | dotenv_env
        _instance_host_rx = re_compile(r"^BUNKERWEB_INSTANCE_HOST(?:_(?P<idx>\d+))?$")
        _group_suffixes = sorted({(m.group("idx") or "0") for key in declared_env for m in (_instance_host_rx.match(key),) if m}, key=int)
        for _idx in _group_suffixes:
            _suffix = "" if _idx == "0" else f"_{_idx}"
            _raw_host = declared_env.get(f"BUNKERWEB_INSTANCE_HOST{_suffix}", "").strip()
            if not _raw_host:
                continue
            _listen_https_env = declared_env.get(f"BUNKERWEB_INSTANCE_LISTEN_HTTPS{_suffix}")
            _register_instance(
                _raw_host,
                listen_https=(_listen_https_env.strip().lower() == "yes") if _listen_https_env is not None else None,
                port=declared_env.get(f"BUNKERWEB_INSTANCE_PORT{_suffix}"),
                https_port=declared_env.get(f"BUNKERWEB_INSTANCE_HTTPS_PORT{_suffix}"),
                server_name=declared_env.get(f"BUNKERWEB_INSTANCE_SERVER_NAME{_suffix}"),
                credential=declared_env.get(f"BUNKERWEB_INSTANCE_API_TOKEN{_suffix}"),
                tls_mode=declared_env.get(f"BUNKERWEB_INSTANCE_TLS_MODE{_suffix}"),
                tls_fingerprint=declared_env.get(f"BUNKERWEB_INSTANCE_TLS_FINGERPRINT{_suffix}"),
            )

        # Flat BUNKERWEB_INSTANCES list (all inherit the global API config).
        for bw_instance in settings.get("BUNKERWEB_INSTANCES", "").split():
            _register_instance(bw_instance)

        changes = []
        changed_plugins = set()
        # A scheduler that replays its database snapshot names what the operator declared: the rest of the file is not.
        declared = getenv("SAVE_CONFIG_DECLARED_KEYS")
        explicit_keys = config.explicit_keys if declared is None else config.explicit_keys & set(declared.split())
        err = db.save_config(settings, args.method, changed=False, explicit_keys=explicit_keys)

        if isinstance(err, str) and err.startswith(SAVE_REFUSAL_PREFIX):
            # A data-loss guard judged this input partial (an empty or half-loaded environment). The custom
            # configurations and the instances come from the same input: writing them would delete rows.
            LOGGER.error(f"Couldn't save config to database : {err}. The custom configs and the instances were not saved either")
            sys_exit(1)
        elif isinstance(err, str):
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

        # One rebuild, not "delete every manual row then re-add each one". The old shape dropped
        # any control-plane-minted credential and the enrollment that produced it on EVERY config
        # save, which is why `manual` rows were not enrollable at all; `update_instances()` now
        # carries those columns across for a hostname that is still declared here, and drops them
        # with the row for one that has disappeared from the environment (PO ruling 2026-09-02).
        err = db.update_instances(
            [
                {
                    "hostname": inst["hostname"],
                    "name": "manual instance",
                    "status": "loading",
                    "env": {
                        "API_HTTP_PORT": inst["port"],
                        "API_HTTPS_PORT": inst["https_port"],
                        "API_LISTEN_HTTPS": "yes" if inst["listen_https"] else "no",
                        "API_SERVER_NAME": inst["server_name"],
                        # None when the operator declared no BUNKERWEB_INSTANCE_API_TOKEN_n, which
                        # is what lets an enrolled row keep the credential it was minted.
                        "API_TOKEN": inst["credential"],
                    },
                    "tls_mode": inst["tls_mode"],
                    "tls_fingerprint": inst["tls_fingerprint"],
                }
                for inst in instance_defs
            ],
            method="manual",
            changed=False,
        )

        if err:
            LOGGER.warning(f"Couldn't save the declared instances to database : {err}, instances may be incorrect")
        else:
            LOGGER.info(f"{len(instance_defs)} declared instance(s) successfully saved to database")

        changes.append("instances")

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

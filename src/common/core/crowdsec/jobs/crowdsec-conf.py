#!/usr/bin/env python3

from os import getenv, sep
from os.path import join
from pathlib import Path
from sys import exit as sys_exit, path as sys_path
from traceback import format_exc

for deps_path in [join(sep, "usr", "share", "bunkerweb", *paths) for paths in (("deps", "python"), ("utils",), ("db",))]:
    if deps_path not in sys_path:
        sys_path.append(deps_path)

from jinja2 import Environment, FileSystemLoader
from logger import getLogger  # type: ignore
from jobs import Job  # type: ignore

from common_utils import bytes_hash  # type: ignore
from crowdsec_conf_utils import TLS_CERT_NAME, TLS_KEY_NAME, get_services, render_variables, resolve_tls_client

LOGGER = getLogger("CROWDSEC")
PLUGIN_PATH = Path(sep, "usr", "share", "bunkerweb", "core", "crowdsec")
# Where the instances read what this job caches (the bouncer loads the files named in crowdsec.conf)
CACHE_PATH = Path(sep, "var", "cache", "bunkerweb", "crowdsec")
CONF_NAME = "crowdsec.conf"
status = 0

try:
    # CROWDSEC_* settings are per-service, so each activated service gets its own
    # rendered configuration under its own job cache service_id.
    services, disabled = get_services(getenv)

    # Built before the no-service exit: disabling CrowdSec on the last service is exactly when
    # the stale cleanup below has to run, and exiting first left every rendered configuration,
    # API key included, on disk forever.
    JOB = Job(LOGGER, __file__)

    if services:
        template = Environment(loader=FileSystemLoader(PLUGIN_PATH.joinpath("misc"))).get_template(CONF_NAME)

        for service in services:
            label = service or "the whole instance"
            tls_files = None
            tls_client, tls_error = resolve_tls_client(getenv, service)
            if tls_error:
                # Rendered without paths: the bouncer then refuses to start for this service instead of
                # quietly going back to the API key.
                status = 2
                LOGGER.error(f"TLS client authentication of the CrowdSec API for {label} is unusable : {tls_error}")
            elif tls_client:
                for warning in tls_client["warnings"]:
                    LOGGER.warning(f"{label}: CrowdSec API client certificate {warning}")
                results = []
                for name, blob in ((TLS_CERT_NAME, tls_client["cert"]), (TLS_KEY_NAME, tls_client["key"])):
                    cached, err = JOB.cache_file(name, blob, service_id=service, checksum=bytes_hash(blob))
                    if not cached:
                        status = 2
                        LOGGER.error(f"Error while caching {name} for {label} : {err}")
                    results.append(cached)
                if all(results):
                    tls_files = (str(CACHE_PATH.joinpath(service, TLS_CERT_NAME)), str(CACHE_PATH.joinpath(service, TLS_KEY_NAME)))

            content = template.render(**render_variables(getenv, service, tls_files)).encode()
            cached, err = JOB.cache_file(CONF_NAME, content, service_id=service)
            if not cached:
                status = 2
                LOGGER.error(f"Error while caching {CONF_NAME} file for {label} : {err}")

            if not tls_client and not tls_error:
                # The private key must not outlive the setting that asked for it
                for name in (TLS_CERT_NAME, TLS_KEY_NAME):
                    if JOB.job_path.joinpath(service, name).is_file():
                        deleted, err = JOB.del_cache(name, service_id=service)
                        if not deleted:
                            LOGGER.warning(f"Couldn't remove stale {name} for {label} : {err}")

    # Drop configurations left behind by services that no longer use CrowdSec, and the
    # instance-wide one written by older versions in multisite. They hold the API key.
    #
    # In multisite the service lists are built from SERVER_NAME, so empty on both sides means the
    # environment named nothing at all: a partial or racing job environment produces that exactly
    # like a real "nothing configured" does, and there is no evidence of what is stale. Sweeping
    # then would delete every service's configuration on the strength of a missing variable.
    # Outside multisite the instance is the single service and ([], []) is determinate: CrowdSec
    # is off, and the rendered configuration with its API key is precisely what must go.
    multisite = getenv("MULTISITE", "no") == "yes"
    stale = set(disabled)

    if services or disabled or not multisite:
        if services != [""]:
            stale.add("")
        # `disabled` only names services SERVER_NAME still lists, but Job() restores a cached file
        # for every service_id the database holds, so one dropped from SERVER_NAME entirely would
        # be put back on every run and never swept. Sweep by what is on disk instead.
        if JOB.job_path.is_dir():
            for entry in JOB.job_path.iterdir():
                if entry.is_dir() and entry.name not in services:
                    stale.add(entry.name)

    for service in sorted(stale):
        for name in (CONF_NAME, TLS_CERT_NAME, TLS_KEY_NAME):
            if JOB.job_path.joinpath(service, name).is_file():
                deleted, err = JOB.del_cache(name, service_id=service)
                if not deleted:
                    LOGGER.warning(f"Couldn't remove stale {name} for {service or 'the whole instance'} : {err}")

    if not services:
        LOGGER.info("CrowdSec is not activated, skipping generation...")
    else:
        LOGGER.info(f"CrowdSec configuration successfully generated for {len(services)} service(s)")
except SystemExit as e:
    status = e.code
except BaseException as e:
    status = 2
    LOGGER.debug(format_exc())
    LOGGER.error(f"Exception while running crowdsec-conf.py :\n{e}")

sys_exit(status)

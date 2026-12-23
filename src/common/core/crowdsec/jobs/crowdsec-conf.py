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
from common_utils import bytes_hash  # type: ignore
from logger import getLogger  # type: ignore
from jobs import Job  # type: ignore

from crowdsec_conf_utils import TLS_CERT_NAME, TLS_KEY_NAME, get_services, render_variables, resolve_tls_client

LOGGER = getLogger("CROWDSEC")
PLUGIN_PATH = Path(sep, "usr", "share", "bunkerweb", "core", "crowdsec")
# Where the instances read what this job caches (the bouncer loads the files named in crowdsec.conf)
CACHE_PATH = Path(sep, "var", "cache", "bunkerweb", "crowdsec")
CONF_NAME = "crowdsec.conf"
status = 0


def remove_cached(job, service: str, names: tuple, status: int) -> int:
    """Remove the cached files of one service as one set (a push between two removals would ship a key without its certificate)."""
    if not any(job.job_path.joinpath(service, name).is_file() for name in names):
        return status
    deleted, err, removed = job.del_caches(names, service_id=service)
    if not deleted:
        LOGGER.warning(f"Couldn't remove stale {', '.join(names)} for {service or 'the whole instance'} : {err}")
        # Files that left the cache in spite of the failure are a change the push must still carry (3: changed, run failed)
        if removed:
            status = 3
    elif removed and status == 0:
        # A removal has to reach the instances too: until a push happens they keep the deleted files
        # on disk and the bouncer keeps checking that service.
        status = 1
    return status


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
            tls_changed = False
            tls_client, tls_error = resolve_tls_client(getenv, service)
            if tls_error:
                # Rendered without paths: the bouncer then refuses to start for this service instead of
                # quietly going back to the API key.
                status = 2
                LOGGER.error(f"TLS client authentication of the CrowdSec API for {label} is unusable : {tls_error}")
            elif tls_client:
                pair = {TLS_CERT_NAME: tls_client["cert"], TLS_KEY_NAME: tls_client["key"]}
                cached = True
                if any(bytes_hash(blob) != JOB.cache_hash(name, service_id=service) for name, blob in pair.items()):
                    # One unit: a push between two separate writes would ship a new certificate with the old key (or the reverse)
                    # and the bouncer's mTLS authentication to the Local API would fail on the instances.
                    cached, err = JOB.cache_files(pair, service_id=service)
                    if not cached:
                        status = 2
                        LOGGER.error(f"Error while caching {TLS_CERT_NAME} and {TLS_KEY_NAME} for {label} : {err}")
                    else:
                        tls_changed = True
                if cached:
                    tls_files = (str(CACHE_PATH.joinpath(service, TLS_CERT_NAME)), str(CACHE_PATH.joinpath(service, TLS_KEY_NAME)))

            if not tls_client and not tls_error:
                # The private key must not outlive the setting that asked for it
                status = remove_cached(JOB, service, (TLS_CERT_NAME, TLS_KEY_NAME), status)

            content = template.render(**render_variables(getenv, service, tls_files)).encode()

            # Exiting 1 is the ONLY thing that ships these files. The worker pushes
            # /var/cache/bunkerweb to every instance and reloads them exactly when a job exits 1
            # (`if ret == 1 and apis:`, src/worker/tasks.py:426); `plugin.json`'s "reload" flag is
            # persisted but never consulted for that decision. It matters more here than for the
            # other cache-shipping plugins: the bouncers are built once, in init_by_lua
            # (crowdsec.lua), and only a reload re-runs that -- so a configuration that never
            # triggers one is never applied at all. This job is also `every: once`, so unlike the
            # hourly downloaders it gets no second attempt to piggyback on another job's push.
            new_hash = bytes_hash(content)
            if new_hash == JOB.cache_hash(CONF_NAME, service_id=service):
                LOGGER.info(f"{CONF_NAME} for {label} is unchanged, reload is not needed")
                if tls_changed and status == 0:
                    # A rotated certificate is read when the bouncer is built, so it needs the reload as well
                    status = 1
                continue

            cached, err = JOB.cache_file(CONF_NAME, content, service_id=service, checksum=new_hash)
            if not cached:
                status = 2
                LOGGER.error(f"Error while caching {CONF_NAME} file for {label} : {err}")
            elif status == 0:
                status = 1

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
        status = remove_cached(JOB, service, (CONF_NAME, TLS_CERT_NAME, TLS_KEY_NAME), status)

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

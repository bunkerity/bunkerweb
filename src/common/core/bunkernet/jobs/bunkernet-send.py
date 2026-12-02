#!/usr/bin/env python3

from datetime import datetime, timedelta
from itertools import chain
from json import dumps, loads
from os import getenv, sep
from os.path import join
from sys import exit as sys_exit, path as sys_path
from time import sleep
from traceback import format_exc

for deps_path in [join(sep, "usr", "share", "bunkerweb", *paths) for paths in (("deps", "python"), ("utils",), ("api",), ("db",))]:
    if deps_path not in sys_path:
        sys_path.append(deps_path)

from bunkernet import send_reports

from API import API  # type: ignore
from ApiCaller import ApiCaller  # type: ignore
from logger import getLogger  # type: ignore
from jobs import Job  # type: ignore

LOGGER = getLogger("BUNKERNET.SEND")
exit_status = 0

BATCH_SIZE = 100
MAX_CACHED_REPORTS = 10000
# Same allowlist as REPORT_HEADERS in bunkernet.lua, applied when BUNKERNET_FILTER_HEADERS is yes.
REPORT_HEADERS = ("user-agent", "accept", "accept-encoding", "accept-language", "content-type", "content-length")
# Never sent, whatever BUNKERNET_FILTER_HEADERS says (CREDENTIAL_HEADERS in bunkernet.lua).
CREDENTIAL_HEADERS = ("cookie", "authorization", "proxy-authorization")


def is_filtered(report: dict) -> bool:
    """BUNKERNET_FILTER_HEADERS for the report's service, the global value when the service is unknown."""
    value = getenv("BUNKERNET_FILTER_HEADERS", "no")
    if getenv("MULTISITE", "no") == "yes":
        value = getenv(f"{report.get('server_name')}_BUNKERNET_FILTER_HEADERS", value)
    return value == "yes"


def is_header_or_cookie(name) -> bool:
    return isinstance(name, str) and name.lstrip("&").split(":", 1)[0].upper() in ("REQUEST_HEADERS", "REQUEST_COOKIES")


def is_credential_match(name) -> bool:
    """A match on a cookie, a credential header or a whole header collection (see is_credential_match in bunkernet.lua)."""
    if not isinstance(name, str):
        return False
    variable, _, header = name.lstrip("&").partition(":")
    variable = variable.upper()
    return variable == "REQUEST_COOKIES" or (variable == "REQUEST_HEADERS" and (not header or header.lower() in CREDENTIAL_HEADERS))


def blank_matched_values(report: dict, is_blanked, always_drop_unpaired: bool) -> None:
    """Blank the matched values whose variable is_blanked says so; drop them when the pairing with their names is unknown."""
    data = report.get("data")
    if not isinstance(data, dict) or "matched_vars" not in data:
        return
    values, names = data["matched_vars"], data.get("matched_var_names")
    if isinstance(values, list) and isinstance(names, list) and len(values) == len(names):
        data["matched_vars"] = ["" if is_blanked(name) else value for value, name in zip(values, names)]
    elif always_drop_unpaired or not isinstance(names, list) or any(is_blanked(name) for name in names):
        del data["matched_vars"]


def scrub_credentials(report: dict) -> dict:
    """Whatever the setting: no credential header, and no value matched in a credential variable (see bunkernet.lua)."""
    if isinstance(report.get("headers"), dict):
        report["headers"] = {name: value for name, value in report["headers"].items() if str(name).lower() not in CREDENTIAL_HEADERS}
    blank_matched_values(report, is_credential_match, False)
    return report


def filter_report(report: dict) -> dict:
    """Keep only allowlisted headers and blank matched header/cookie values (see get_report_data in bunkernet.lua)."""
    if isinstance(report.get("headers"), dict):
        report["headers"] = {name: value for name, value in report["headers"].items() if name.lower() in REPORT_HEADERS}
    blank_matched_values(report, is_header_or_cookie, True)
    return report


def send_pending_reports(reports: list, force_send: bool, send, persist, logger) -> tuple:
    """Send reports to BunkerNet in batches, recording what is still owed after every batch.

    Returns ``(remaining_reports, cache_failed)``.

    The persist used to happen only once, after every batch had gone out. Delivery is
    at-least-once (``src/worker/app.py``), so a worker killed part-way through -- most likely
    during the two-second sleep between batches, which is where this job spends nearly all of
    its wall-clock -- was redelivered, re-read an untouched ``reports.json`` and re-sent every
    batch it had already delivered. Persisting per batch bounds the duplicate to the single
    batch in flight.

    ``send`` and ``persist`` are injected so the loop is testable; the module-level script is a
    thin caller.
    """
    remaining = len(reports)
    while force_send or remaining >= BATCH_SIZE:
        force_send = False

        batch, reports = reports[:BATCH_SIZE], reports[BATCH_SIZE:]

        logger.info(f"Sending {len(batch)} / {remaining} reports to BunkerNet API ...")
        ok, status, data = send(batch)
        logger.debug(f"Send reports API reply - ok: {ok}, status: {status}, data: {data}")

        if not ok or status in (429, 403):
            reports = batch + reports  # Add batch back to reports

            if not ok:
                logger.error(f"Error while sending data to BunkerNet API: {data}")
            elif status == 429:
                logger.warning("BunkerNet API rate limit reached, will retry later")
            else:  # status == 403
                logger.warning("BunkerNet instance banned, will retry later")
            return reports, False

        remaining = len(reports)

        # Record the send before sleeping, not after the loop.
        if not persist(reports):
            return reports, True

        if remaining >= BATCH_SIZE:
            logger.info("Sleeping 2 seconds before next batch...")
            sleep(2)

    return reports, False


try:
    # Check if at least a server has BunkerNet activated
    bunkernet_activated = False
    # Multisite case
    if getenv("MULTISITE", "no") == "yes":
        for first_server in getenv("SERVER_NAME", "www.example.com").split():
            if getenv(f"{first_server}_USE_BUNKERNET", "yes") == "yes":
                bunkernet_activated = True
                break
    # Singlesite case
    elif getenv("USE_BUNKERNET", "yes") == "yes":
        bunkernet_activated = True

    if not bunkernet_activated:
        LOGGER.info("BunkerNet is not activated, skipping download...")
        sys_exit(0)

    JOB = Job(LOGGER, __file__)

    db_metadata = JOB.db.get_metadata()

    if isinstance(db_metadata, str) or db_metadata["scheduler_first_start"]:
        LOGGER.info("First start of the scheduler, skipping send...")
        sys_exit(0)

    # Get ID from cache
    bunkernet_id = JOB.get_cache("instance.id", job_name="bunkernet-register")
    if bunkernet_id:
        LOGGER.info("Successfully retrieved BunkerNet ID from db cache")
    else:
        LOGGER.info("No BunkerNet ID found in db cache")

    # Check if ID is present
    if not bunkernet_id:
        LOGGER.warning("Not sending BunkerNet data because instance is not registered")
        sys_exit(2)

    instance_id = bunkernet_id.decode("utf-8").strip()

    # Create API instances for each database instance (HTTPS-aware)
    apis = [api for api in (API.try_from_instance(instance, logger=LOGGER) for instance in JOB.db.get_instances(with_credential=True)) if api is not None]

    apiCaller = ApiCaller(apis)

    # Get reports from all instances
    resp, instances_data = apiCaller.send_to_apis("GET", "/bunkernet/reports", response=True)

    instance_reports = []
    if resp:
        # Extract and sort requests using chain to flatten the nested lists
        instance_reports = list(chain.from_iterable((data.get("msg", []) for data in instances_data.values() if data.get("status", "ko") == "success")))

    cached_data = loads(JOB.get_cache("reports.json") or "{}")

    if not cached_data:
        cached_data = {"created": datetime.now().astimezone().isoformat(), "reports": []}

    # Instance inputs need not be sorted. Send oldest first; cache retains the newest.
    reports = sorted(chain(cached_data.get("reports", []), instance_reports), key=lambda x: datetime.fromisoformat(x["date"]))

    # Cached reports may predate the Lua filter. Drop the credentials from all of them, and apply the allowlist only
    # where the service policy asks for it, before sending or persisting.
    reports = [filter_report(report) if is_filtered(report) else report for report in map(scrub_credentials, reports)]

    # Check if forced send is needed due to time
    force_send = datetime.fromisoformat(cached_data["created"]) + timedelta(hours=24) < datetime.now().astimezone()

    if force_send:
        LOGGER.info("Forcing send of cached reports as they are older than 24 hours")

    def cache_remaining_reports(remaining_reports: list) -> bool:
        """Persist the reports still owed to BunkerNet."""
        if len(remaining_reports) > MAX_CACHED_REPORTS:
            LOGGER.warning(f"Dropping the {len(remaining_reports) - MAX_CACHED_REPORTS} oldest unsent reports, keeping the newest {MAX_CACHED_REPORTS}")
            remaining_reports = remaining_reports[-MAX_CACHED_REPORTS:]
        cached_data["reports"] = remaining_reports
        cached, err = JOB.cache_file("reports.json", dumps(cached_data, separators=(",", ":")).encode())
        if not cached:
            LOGGER.error(f"Failed to cache reports.json :\n{err}")
        return cached

    reports, cache_failed = send_pending_reports(reports, force_send, lambda batch: send_reports(batch, instance_id), cache_remaining_reports, LOGGER)
    if cache_failed:
        exit_status = 2

    if reports:
        LOGGER.info(f"Caching {len(reports)} reports...")
        # `status` was assigned here instead of `exit_status`, so a failure to cache the
        # outstanding reports was reported as a success and silently dropped them.
        if not cache_remaining_reports(reports):
            exit_status = 2
    else:
        deleted, err = JOB.del_cache("reports.json")
        if not deleted:
            LOGGER.warning(f"Couldn't delete reports.json from cache : {err}")
except SystemExit as e:
    exit_status = e.code
except BaseException as e:
    exit_status = 2
    LOGGER.debug(format_exc())
    LOGGER.error(f"Exception while running bunkernet-send.py :\n{e}")

sys_exit(exit_status)

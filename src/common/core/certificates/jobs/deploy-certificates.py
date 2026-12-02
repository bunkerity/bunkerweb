#!/usr/bin/env python3

"""Materialize the certificate attached to each service so NGINX can serve it.

The inventory is the source of truth; this job is the only thing that turns an attachment
into files on an instance. It writes ``cert.pem``/``key.pem`` under this plugin's cache
directory, which the ordinary Jobs_cache -> push-configs -> instance ``/cache`` path ships
untouched, and ``certificates.lua`` reads at init. Exiting with 1 tells the worker material
changed, which triggers exactly that push and a reload.
"""

from os import sep
from os.path import join
from sys import exit as sys_exit, path as sys_path
from traceback import format_exc

for deps_path in [join(sep, "usr", "share", "bunkerweb", *paths) for paths in (("deps", "python"), ("utils",), ("db",))]:
    if deps_path not in sys_path:
        sys_path.append(deps_path)

from logger import getLogger  # type: ignore
from jobs import defer_change_acknowledgement  # type: ignore
from jobs import Job  # type: ignore

LOGGER = getLogger("CERTIFICATES")
JOB = Job(LOGGER, __file__)

# Snapshot the change flags before reading anything we are about to act on, so the
# acknowledgement at the end can compare-and-clear: a certificate change that lands while this
# job runs keeps a newer watermark, is not acknowledged, and is picked up on the next poll.
METADATA_SNAPSHOT = JOB.db.get_metadata()

# Exit bits, added and never one replacing the other: CHANGED (1) says material was written and must be published, FAILED (2) says a service could not be
# deployed. 3 publishes like 1 but is recorded as a failed run, so a deployed certificate is not stranded behind another service's failure.
CHANGED = 1
FAILED = 2

status = 0
changed = False
failed_any = False


def renew_due_self_signed() -> None:
    """Renew self-signed inventory certificates whose renewal date has passed.

    Best-effort per certificate: ``renew_self_signed_certificate`` already records its own
    failure on the row, so one bad certificate must not stop the others from renewing or
    stop the deployment below from running.
    """
    for resource_id in JOB.db.get_self_signed_certificates_due_for_renewal():
        error = JOB.db.renew_self_signed_certificate(resource_id)
        if error:
            LOGGER.error(f"Could not renew self-signed certificate {resource_id} : {error}")
        else:
            LOGGER.info(f"Renewed self-signed certificate {resource_id}")


def deployed_services() -> set:
    """Services that currently have deployed material, on disk or only in the database.

    The rows count too: a withdrawal the database refused keeps its rows, and a wiped local cache leaves nothing but them. Reading the directories alone would
    forget a service whose revoked certificate and key the database still holds."""
    services = set()
    if JOB.job_path.is_dir():
        services = {directory.name for directory in JOB.job_path.iterdir() if directory.is_dir()}
    rows = JOB.db.get_jobs_cache_files(with_data=False, job_name=JOB.job_name)
    if isinstance(rows, list):
        services.update(row["service_id"] for row in rows if row.get("service_id"))
    return services


def attached_services() -> set:
    """Services whose non-revoked attachment must survive a temporary decrypt failure."""
    services = set()
    offset = 0
    while True:
        page = JOB.db.get_certificates(offset=offset, limit=500)
        if not isinstance(page, dict):
            return services
        items = page["items"]
        for certificate in items:
            if not certificate["revoked"]:
                services.update(attachment["service_id"] for attachment in certificate["attachments"])
        offset += len(items)
        if offset >= page["total"] or not items:
            return services


def must_push_instead_of_acknowledging(status: int, snapshot: dict) -> bool:
    """Whether a run that wrote nothing still owes the instances a push.

    `status == 0` means this run wrote no material, which is the same as "the instances have it"
    only when the change flag is already down. When it is still raised, an earlier run wrote the
    material to this worker's cache and its push never landed: the fingerprint check then
    short-circuits every service, nothing is written, and acknowledging here would record a
    delivery the instances never received -- with no periodic re-push to save it, since
    `push-configs` runs `once`.
    """
    return status == 0 and bool(snapshot.get("certificates_changed"))


try:
    renew_due_self_signed()

    deployable = JOB.db.get_deployable_certificates()
    still_attached = attached_services()

    for service_id, certificate in deployable.items():
        # The fingerprint is the identity of the material: comparing it to what is already
        # on disk keeps an unchanged certificate from re-triggering a push and a reload on
        # every run of this job.
        previous = JOB.get_cache("fingerprint", service_id=service_id)
        if previous is not None and previous.decode(errors="replace").strip() == certificate["fingerprint"]:
            LOGGER.info(f"Certificate {certificate['name']} already deployed for service {service_id}")
            continue

        # One set, the fingerprint (the "already deployed" marker) last: a certificate next to the previous key, or a marker for files that were never
        # stored, would be delivered as a pair nginx cannot load.
        cached, err = JOB.cache_files(
            {
                "cert.pem": certificate["certificate_pem"],
                "key.pem": certificate["private_key_pem"],
                "fingerprint": certificate["fingerprint"].encode(),
            },
            service_id=service_id,
        )
        if not cached:
            LOGGER.error(f"Error while caching the certificate of service {service_id} : {err}")
            failed_any = True
            continue

        LOGGER.info(f"Deployed certificate {certificate['name']} ({certificate['source']}) for service {service_id}")
        changed = True

    # A detached, deleted or revoked certificate must stop being served: dropping its files
    # lets the settings-driven providers take the service back over on the next reload.
    for service_id in deployed_services() - set(deployable) - still_attached:
        LOGGER.info(f"No certificate attached to service {service_id} anymore, removing its deployed material")
        # One set, in one transaction: the push that follows must not acknowledge a withdrawal the database still holds (the revoked certificate and key).
        # A refusal keeps the files and the rows, so this service is found again by the next run, which the raised change flag guarantees.
        deleted, err, stored = JOB.del_caches(("cert.pem", "key.pem", "fingerprint"), service_id=service_id)
        if not deleted:
            LOGGER.error(f"Error while removing the deployed material of service {service_id} : {err}")
            failed_any = True
        # On a failure `stored` holds the files that left the cache although the outcome is unknown: they count as a change, so the run fails and publishes.
        # What the withdrawal itself found stored decides: a directory with nothing stored in it is not a withdrawal the instances need to hear about.
        changed = changed or bool(stored)

    # A service attached to a certificate that was not deployable (its private key cannot be decrypted) keeps its previous files, which `still_attached` protects,
    # but this run did not deploy it: counting it as done would let the pending change be acknowledged.
    for service_id in sorted(still_attached - set(deployable)):
        LOGGER.error(
            f"The certificate attached to service {service_id} could not be deployed (its private key cannot be decrypted), keeping its previous material"
        )
        failed_any = True

    if not deployable and not changed:
        LOGGER.info("No certificate attached to any service, nothing to deploy")
    status = (CHANGED if changed else 0) | (FAILED if failed_any else 0)
except SystemExit as e:
    status = e.code
except BaseException as e:
    # What the run already wrote is still material the instances must receive.
    status = (CHANGED if changed else 0) | (FAILED if failed_any else 0) | FAILED
    LOGGER.debug(format_exc())
    LOGGER.error(f"Exception while running deploy-certificates.py :\n{e}")

# Acknowledge the certificate change this run applied -- but only once it has actually reached the
# instances. The scheduler used to clear this flag in the same iteration that *dispatched* the job,
# so a run that never happened left nothing to re-dispatch. Clearing it here instead meant "the job
# ran", which is still not "the instances have it": this job writes the material and exits 1, and
# the /cache push and reload happen afterwards in the worker's debounced reload path, so a failure
# THERE was recorded as a success and every instance kept serving the previous certificate.
#
# status 1 means material was written and a reload will follow, so the acknowledgement travels with
# that push and lands only if it succeeds. Statuses 2 and 3 mean a service could not be deployed: the
# flag is the only thing that makes the scheduler dispatch this job again for it, so it stays raised
# (3 still publishes what was deployed, the retry skips it by fingerprint). status 0 means nothing was written -- which is only the
# same as "delivered" when the flag is already down.
#
# It is not when the flag is still raised: an earlier run wrote the material to this worker's cache
# and its push never landed, so the fingerprint check above short-circuits every service, `changed`
# stays False, and releasing the flag here would record a delivery the instances never received --
# with no periodic re-push to save it, since `push-configs` runs `once`. Ask for the push instead,
# and let the acknowledgement travel with it. A redundant push is the cost of being wrong the other
# way, and the reload path is idempotent.
if must_push_instead_of_acknowledging(status, METADATA_SNAPSHOT):
    LOGGER.info("Certificate material is already cached but the change is still pending, requesting a push")
    status = 1

if status == 1:
    error = defer_change_acknowledgement(("certificates",), METADATA_SNAPSHOT, LOGGER)
    if error:
        # Falling back to clearing now would re-introduce the bug; leaving the flag set costs a
        # redundant redeploy, which the scheduler already knows how to do.
        LOGGER.error(f"Could not defer the certificate acknowledgement, leaving the change pending: {error}")
elif status == 0:
    error = JOB.db.clear_applied_changes(METADATA_SNAPSHOT, ("certificates",))
    if error:
        LOGGER.error(f"Could not acknowledge the applied certificate changes: {error}")

sys_exit(status)

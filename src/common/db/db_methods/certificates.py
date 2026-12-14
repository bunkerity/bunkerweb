#!/usr/bin/env python3
"""First-class certificate resource persistence."""

from datetime import datetime, timedelta, timezone
from json import JSONDecodeError, dumps, loads
from tarfile import TarError
from typing import Any, Dict, List, Optional
from uuid import uuid4

from certificate_utils import certificate_status, decrypt_private_key, encrypt_private_key, parse_certificate, read_certbot_cache, renew_self_signed  # type: ignore
from cryptography.exceptions import InvalidTag
from model import Certificates, Metadata, ResourceAttachments, Resources, Services  # type: ignore
from plugin_extensions import iter_certificate_sources  # type: ignore
from sqlalchemy import delete, or_, select, update
from sqlalchemy.exc import IntegrityError

from .common import RESOURCE_LOCK_ERROR, DatabaseMixinBase, lock_refused, refuses_on_lock_loss, write_session

# Sources shipped in the image. Any other plugin — core, pro or external — joins them by
# declaring ``extensions.certificate_source`` in its plugin.json, so a PRO certificate
# provider owns inventory rows without a core change or a schema migration.
BUILTIN_CERTIFICATE_SOURCES = frozenset(("letsencrypt", "customcert", "selfsigned"))
CERTIFICATE_PROVIDER_METADATA_KEYS = frozenset(("cache_checksum", "cert_name", "legacy", "managed_by", "service_ids"))


def begin_resource_write(session) -> str:
    """SQLite only: take the single writer slot as the first statement of the session.

    A deferred SQLite transaction reads from a snapshot, so a check-then-write whose check
    passed can be overtaken by another writer's commit. ``BEGIN IMMEDIATE`` makes the check read
    after every earlier writer committed. The other engines serialize on the row lock taken by
    :func:`lock_resource` and need nothing here. A refused slot raises, and the session's lock
    boundary (:func:`write_session`) turns it into the retryable refusal. Returns ``""``.
    """
    if session.get_bind().dialect.name == "sqlite":
        session.connection().exec_driver_sql("BEGIN IMMEDIATE")
    return ""


def lock_resource(session, resource_id: str, resource_type: str, missing: str) -> str:
    """Lock a resource's ``bw_resources`` row so an attach and a delete of it cannot interleave.

    Lock order of the writers that need this: attach takes the ``Services`` row, then this
    row; delete takes this row alone and never a service row. The row is deleted and
    referenced by every attachment, so both sides contend on the same one. Returns ``missing``
    when the row is gone (the other writer won), ``""`` once the lock is held until commit or
    rollback. An engine that gives up waiting raises, and the session's lock boundary turns it
    into the retryable refusal.
    """
    found = session.execute(select(Resources.id).where(Resources.id == resource_id, Resources.type == resource_type).with_for_update()).first()
    return "" if found else missing


def clear_primary(session, service_id: str) -> None:
    """Make no certificate primary for a service, locking its attachment rows in id order first.

    The caller holds the ``Services`` row. A bare ``UPDATE`` locks the rows in whatever order the
    engine scans them, which can invert against a writer that locks some of the same rows in another
    order (the stale sweep, ``sync_managed_attachments``); both lock by ascending id.
    """
    session.execute(select(ResourceAttachments.id).where(ResourceAttachments.service_id == service_id).order_by(ResourceAttachments.id).with_for_update())
    session.execute(update(ResourceAttachments).where(ResourceAttachments.service_id == service_id).values(is_primary=False))


def _json_object(value: Optional[dict]) -> str:
    return dumps(value or {}, sort_keys=True, separators=(",", ":"))


def _load_json(value: Optional[str], fallback):
    try:
        parsed = loads(value or "")
    except (JSONDecodeError, TypeError):
        return fallback
    return parsed


def _next_renewal(valid_from: datetime, valid_to: datetime) -> datetime:
    """When a certificate this long-lived should be renewed.

    A flat "30 days before expiry" is wrong for anything that does not live much longer than
    that: `SELF_SIGNED_SSL_EXPIRY=30` puts the renewal date at issuance, so the certificate is
    due the moment it exists and every run of deploy-certificates renews it again, each one
    re-issuing material and pushing it to the whole fleet. Renew at a third of the remaining
    lifetime instead, capped at the usual 30 days for ordinary year-long certificates.
    """
    lifetime = valid_to - valid_from
    return valid_to - min(timedelta(days=30), max(lifetime / 3, timedelta(minutes=1)))


class DatabaseCertificatesMixin(DatabaseMixinBase):
    """Certificate CRUD, assignment and self-signed renewal."""

    @staticmethod
    def _flag_certificates_changed(session) -> None:
        """Signal the scheduler that deployed certificate material is out of date.

        Called inside the mutating method's own session so the flag and the change commit
        together: a flag set without the change would trigger a pointless deployment, and a
        change without the flag would sit in the inventory unserved until the next hourly
        run of deploy-certificates.
        """
        session.execute(update(Metadata).where(Metadata.id == 1).values(certificates_changed=True, last_certificates_change=datetime.now().astimezone()))

    def certificate_sources(self) -> Dict[str, dict]:
        """Every accepted certificate source, keyed by id: built-ins plus declared plugins.

        Deliberately uncached: the scan is a handful of small plugin.json reads and only
        runs on certificate writes and listings, whereas a cache would reject a freshly
        installed provider until every component restarted.
        """
        sources = {source: {"label": source, "renews": source == "letsencrypt"} for source in BUILTIN_CERTIFICATE_SOURCES}
        try:
            sources.update(iter_certificate_sources())
        except Exception as exc:  # a malformed plugin tree must not block certificate writes
            self.logger.debug(f"Could not scan plugins for certificate sources: {exc}")
        return sources

    def _certificate_attachments(self, session, resource_ids: List[str]) -> Dict[str, List[dict]]:
        attachments: Dict[str, List[dict]] = {resource_id: [] for resource_id in resource_ids}
        if not resource_ids:
            return attachments
        for row in session.execute(
            select(ResourceAttachments.resource_id, ResourceAttachments.service_id, ResourceAttachments.is_primary)
            .where(ResourceAttachments.resource_id.in_(resource_ids))
            .order_by(ResourceAttachments.service_id)
        ):
            attachments[row.resource_id].append({"service_id": row.service_id, "is_primary": row.is_primary})
        return attachments

    @staticmethod
    def _certificate_dict(resource, certificate, attachments: List[dict]) -> dict:
        return {
            "id": resource.id,
            "name": resource.name,
            "description": resource.description or "",
            "source": certificate.source,
            "common_name": certificate.common_name,
            "sans": _load_json(certificate.sans, []),
            "issuer": certificate.issuer,
            "serial_number": certificate.serial_number,
            "fingerprint": certificate.fingerprint,
            "key_type": certificate.key_type,
            "valid_from": certificate.valid_from.isoformat(),
            "valid_to": certificate.valid_to.isoformat(),
            "status": certificate_status(certificate.valid_from, certificate.valid_to, revoked=certificate.revoked),
            "renewal_metadata": _load_json(certificate.renewal_metadata, {}),
            "last_renewal": certificate.last_renewal.isoformat() if certificate.last_renewal else None,
            "next_renewal": certificate.next_renewal.isoformat() if certificate.next_renewal else None,
            "last_error": certificate.last_error or "",
            "revoked": certificate.revoked,
            "revoked_at": certificate.revoked_at.isoformat() if certificate.revoked_at else None,
            "attachments": attachments,
            "creation_date": resource.creation_date.isoformat(),
            "last_update": resource.last_update.isoformat(),
        }

    def get_certificates(
        self,
        *,
        search: str = "",
        source: str = "",
        status: str = "",
        service_id: str = "",
        offset: int = 0,
        limit: int = 100,
    ) -> Dict[str, Any]:
        with self._db_session() as session:
            query = select(Resources, Certificates).join(Certificates, Certificates.resource_id == Resources.id).order_by(Certificates.valid_to, Resources.name)
            if source:
                query = query.where(Certificates.source == source)
            if search:
                pattern = f"%{search.strip()}%"
                query = query.where(
                    or_(
                        Resources.name.ilike(pattern),
                        Certificates.common_name.ilike(pattern),
                        Certificates.issuer.ilike(pattern),
                        Certificates.fingerprint.ilike(pattern),
                    )
                )
            rows = list(session.execute(query))
            ids = [resource.id for resource, _ in rows]
            attachments = self._certificate_attachments(session, ids)
            items = [self._certificate_dict(resource, certificate, attachments[resource.id]) for resource, certificate in rows]

        if service_id:
            items = [item for item in items if any(attachment["service_id"] == service_id for attachment in item["attachments"])]
        if status:
            items = [item for item in items if item["status"] == status]
        total = len(items)
        offset = max(0, offset)
        limit = max(1, min(limit, 500))
        return {"items": items[offset : offset + limit], "total": total, "offset": offset, "limit": limit}  # noqa: E203

    def get_certificate_details(self, resource_id: str) -> Optional[Dict[str, Any]]:
        with self._db_session() as session:
            row = session.execute(
                select(Resources, Certificates).join(Certificates, Certificates.resource_id == Resources.id).where(Resources.id == resource_id).limit(1)
            ).first()
            if not row:
                return None
            attachments = self._certificate_attachments(session, [resource_id])
            return self._certificate_dict(row[0], row[1], attachments[resource_id])

    def get_deployable_certificates(self) -> Dict[str, Dict[str, Any]]:
        """Certificate material to deploy, keyed by service id.

        One certificate per service: the ``ssl_certificate`` phase serves a single chain per
        SNI, so only the winning attachment is returned — primary first, then most recently
        attached, which keeps a service usable when an attachment was made without ``primary``.
        Revoked certificates are skipped so revoking one falls back to the settings-driven
        providers instead of serving material the operator withdrew; expired ones are still
        deployed, because the operator's explicit attachment outranks our opinion and the
        inventory already reports the expiry. A certificate whose private key cannot be
        decrypted is skipped with its ``last_error`` recorded, so one unreadable key never
        blocks every other service's deployment.
        """
        deployable: Dict[str, Dict[str, Any]] = {}
        undecryptable: List[tuple] = []
        # Resolve the keyring BEFORE opening the session, the way import_certificate does.
        # `_db_session` is not reentrant: it yields the shared scoped session and its `finally`
        # calls `session.remove()`, so a nested `with` -- which is what `_keyring_values` opens
        # the first time it has to read the keyring out of the metadata row -- closes the
        # session this block is holding and detaches everything it loaded.
        keyring = self._keyring_values()
        with self._db_session() as session:
            rows = session.execute(
                select(ResourceAttachments.service_id, Resources.id, Resources.name, Certificates)
                .join(Resources, Resources.id == ResourceAttachments.resource_id)
                .join(Certificates, Certificates.resource_id == Resources.id)
                .where(Certificates.revoked.is_(False))
                .order_by(
                    ResourceAttachments.service_id,
                    ResourceAttachments.is_primary.desc(),
                    ResourceAttachments.creation_date.desc(),
                    ResourceAttachments.id.desc(),
                )
            ).all()

            for service_id, resource_id, name, certificate in rows:
                if service_id in deployable:
                    continue
                try:
                    private_key = decrypt_private_key(
                        certificate.private_key_ciphertext,
                        certificate.private_key_nonce,
                        certificate.private_key_key_id,
                        resource_id,
                        keyring,
                    )
                except (InvalidTag, TypeError, ValueError) as exc:
                    message = str(exc) or exc.__class__.__name__
                    self.logger.error(f"Could not decrypt the private key of certificate {name} attached to {service_id}: {message}")
                    undecryptable.append((resource_id, message))
                    continue
                deployable[service_id] = {
                    "resource_id": resource_id,
                    "name": name,
                    "source": certificate.source,
                    "fingerprint": certificate.fingerprint,
                    "certificate_pem": certificate.certificate_pem.encode(),
                    "private_key_pem": private_key,
                }

            if undecryptable and not self.readonly:
                for resource_id, message in undecryptable:
                    session.execute(update(Certificates).where(Certificates.resource_id == resource_id).values(last_error=message))
                # Best effort on purpose: ``last_error`` is a diagnostic the UI shows, and ``deployable`` (what the caller acts on) is
                # already complete. A refused write only loses the message until the next run records it again; it is logged, not hidden.
                try:
                    session.commit()
                except Exception as exc:
                    self.logger.warning(f"Could not record the decryption errors of {len(undecryptable)} certificate(s): {type(exc).__name__}")

        return deployable

    def get_self_signed_certificates_due_for_renewal(self) -> List[str]:
        """Ids of self-signed certificates whose renewal date has passed.

        Only self-signed material is listed: every other source renews through its own
        provider job — certbot for Let's Encrypt, the provider's own job for a plugin
        source — and an uploaded certificate has no renewal path at all.

        The due check runs in Python rather than SQL because ``next_renewal`` comes back
        naive on some engines, and comparing it to an aware ``now`` in the query would
        behave differently across the four supported databases.
        """
        with self._db_session() as session:
            rows = session.execute(
                select(Certificates.resource_id, Certificates.next_renewal).where(Certificates.source == "selfsigned", Certificates.revoked.is_(False))
            ).all()

        now = datetime.now(timezone.utc)
        due = []
        for resource_id, next_renewal in rows:
            if next_renewal is None:
                continue
            if next_renewal.tzinfo is None:
                next_renewal = next_renewal.replace(tzinfo=timezone.utc)
            if next_renewal <= now:
                due.append(resource_id)
        return due

    @refuses_on_lock_loss(result=lambda message: (message, None))
    def create_certificate(
        self,
        *,
        name: str,
        source: str,
        certificate_pem: bytes,
        private_key_pem: bytes,
        description: str = "",
        service_ids: Optional[List[str]] = None,
        primary: bool = True,
        renewal_metadata: Optional[dict] = None,
        deduplicate: bool = False,
    ) -> tuple[str, Optional[str]]:
        if self.readonly:
            return "The database is read-only, the changes will not be saved", None
        source = source.strip().lower()
        if source not in self.certificate_sources():
            return f"Invalid certificate source: {source}", None
        name = name.strip()
        if not name:
            return "Certificate name is required", None
        service_ids = list(dict.fromkeys(service_id.strip() for service_id in service_ids or [] if service_id.strip()))
        try:
            parsed = parse_certificate(certificate_pem, private_key_pem)
        except (TypeError, ValueError) as exc:
            return str(exc), None

        resource_id = str(uuid4())
        try:
            ciphertext, nonce, key_id = encrypt_private_key(private_key_pem, resource_id, self._keyring_values())
        except ValueError as exc:
            return str(exc), None

        with write_session(self, RESOURCE_LOCK_ERROR) as session:
            duplicate = session.execute(
                select(Certificates.resource_id, Certificates.source).where(Certificates.fingerprint == parsed["fingerprint"]).limit(1)
            ).first()
            if duplicate:
                if deduplicate and duplicate.source == source:
                    return "", duplicate.resource_id
                return f"Certificate fingerprint is already owned by {duplicate.source}", None
            if session.execute(select(Resources.id).where(Resources.type == "certificate", Resources.name == name).limit(1)).first():
                return f"Certificate name {name} already exists", None

            if service_ids:
                # Serialize primary assignment per service; without this lock two
                # concurrent creates can both clear then insert a primary row.
                existing_services = set(session.scalars(select(Services.id).where(Services.id.in_(service_ids)).order_by(Services.id).with_for_update()))
                missing = [service_id for service_id in service_ids if service_id not in existing_services]
                if missing:
                    return f"Unknown service(s): {', '.join(missing)}", None

            now = datetime.now(timezone.utc)
            stored_metadata = dict(renewal_metadata or {})
            if service_ids:
                stored_metadata["service_ids"] = service_ids
            resource = Resources(
                id=resource_id, type="certificate", name=name, description=self._empty_if_none(description), creation_date=now, last_update=now
            )
            resource.certificate = Certificates(
                source=source,
                certificate_pem=parsed["certificate_pem"],
                private_key_ciphertext=ciphertext,
                private_key_nonce=nonce,
                private_key_key_id=key_id,
                common_name=parsed["common_name"],
                sans=dumps(parsed["sans"], separators=(",", ":")),
                issuer=parsed["issuer"],
                serial_number=parsed["serial_number"],
                fingerprint=parsed["fingerprint"],
                key_type=parsed["key_type"],
                valid_from=parsed["valid_from"],
                valid_to=parsed["valid_to"],
                renewal_metadata=_json_object(stored_metadata),
                next_renewal=_next_renewal(parsed["valid_from"], parsed["valid_to"]),
                revoked=False,
            )
            session.add(resource)
            try:
                session.flush()
                for service_id in service_ids:
                    if primary:
                        clear_primary(session, service_id)
                    session.add(ResourceAttachments(resource_id=resource_id, service_id=service_id, is_primary=primary, creation_date=now))
                self._flag_certificates_changed(session)
                session.commit()
            except IntegrityError:
                session.rollback()
                duplicate = session.execute(
                    select(Certificates.resource_id, Certificates.source).where(Certificates.fingerprint == parsed["fingerprint"]).limit(1)
                ).first()
                if duplicate:
                    if deduplicate and duplicate.source == source:
                        return "", duplicate.resource_id
                    return f"Certificate fingerprint is already owned by {duplicate.source}", None
                if session.execute(select(Resources.id).where(Resources.type == "certificate", Resources.name == name).limit(1)).first():
                    return f"Certificate name {name} already exists", None
                return "Certificate could not be created because a conflicting resource was inserted concurrently", None
            except BaseException as exc:
                if lock_refused(exc):
                    raise
                return f"An error occurred while creating certificate: {exc}", None
        return "", resource_id

    @refuses_on_lock_loss(result=lambda message: (message, None))
    def import_certificate(self, **kwargs) -> tuple[str, Optional[str]]:
        """Idempotently create or refresh an imported certificate by fingerprint/name."""
        if self.readonly:
            return "The database is read-only, the changes will not be saved", None

        name = str(kwargs.get("name", "")).strip()
        source = str(kwargs.get("source", "")).strip().lower()
        # Validated here too, not only in create_certificate: the refresh path below reassigns
        # ``certificate.source`` on an existing row, so an unregistered source must not be able
        # to take ownership of a certificate that is already in the inventory.
        if source not in self.certificate_sources():
            return f"Invalid certificate source: {source}", None
        certificate_pem = kwargs.get("certificate_pem", b"")
        private_key_pem = kwargs.get("private_key_pem", b"")
        service_ids = list(dict.fromkeys(kwargs.get("service_ids") or []))
        try:
            parsed = parse_certificate(certificate_pem, private_key_pem)
        except (TypeError, ValueError) as exc:
            return str(exc), None

        with write_session(self, RESOURCE_LOCK_ERROR) as session:
            fingerprint_match = session.execute(
                select(Resources, Certificates)
                .join(Certificates, Certificates.resource_id == Resources.id)
                .where(Certificates.fingerprint == parsed["fingerprint"])
                .limit(1)
            ).first()
            existing = session.execute(
                select(Resources, Certificates)
                .join(Certificates, Certificates.resource_id == Resources.id)
                .where(Resources.type == "certificate", Resources.name == name, Certificates.source == source)
                .limit(1)
            ).first()
            taken_over = False
            if not existing:
                # Provider swap: the same inventory name is already held by a DIFFERENT provider.
                # `bw_resources` carries UniqueConstraint(type, name), so `create_certificate`
                # below can never insert a second row under this name -- and both provider jobs
                # name their entry after the service (`name=first_server`), so every
                # selfsigned <-> customcert <-> letsencrypt swap lands on the same name. Without a
                # takeover the swap wedged the inventory permanently: the new provider's job errored
                # on every run while the withdrawn provider's row stayed behind forever
                # (`sync_managed_attachments` only ever deletes ResourceAttachments rows, never the
                # Resources row). Taking the row over is what the refresh path below was already
                # written for -- it reassigns `certificate.source` unconditionally.
                #
                # Two conditions, and BOTH are load-bearing.
                #
                # 1. `managed_by` must be set -- the row was created by a provider job, not by an
                #    operator. Same discriminator `sync_managed_attachments` uses, and for the same
                #    reason: a certificate uploaded by hand through /certificates carries
                #    `source="customcert"` with no `managed_by`, and silently overwriting an
                #    operator's own upload would be data loss.
                #
                # 2. The row must be RELEASED -- no attachment left at all. A withdrawn provider
                #    announces its release by detaching: its job keeps running even once its
                #    setting is off (the `sync_managed_attachments` call sits outside the
                #    per-service gate in both custom-cert.py and self-signed.py, so it runs with an
                #    empty `keep`), and that detach is the signal this branch waits for. Without
                #    this condition the takeover is UNBOUNDED, and nothing stops
                #    GENERATE_SELF_SIGNED_SSL=yes and USE_CUSTOM_SSL=yes on the SAME service: both
                #    jobs import every day under the same `name=<service>`, each would adopt the
                #    other's row, and since a takeover replaces the material and flags
                #    `certificates_changed`, the deployed leaf would ALTERNATE on every cycle --
                #    and `certificates` sits ahead of both providers in order.json's
                #    ssl_certificate phase, so that flap reaches the wire, it is not just inventory
                #    noise. Requiring a released row keeps that (already broken) configuration
                #    stable-but-noisy, exactly as it was before takeover existed: the first
                #    provider owns the row, the second gets the "already exists" refusal below on
                #    every run. It also stops a multi-service row (a legacy letsencrypt entry
                #    covering several services) being consumed by a single-service provider.
                #
                # A genuine customcert<->selfsigned swap is unaffected: those two providers call
                # sync_managed_attachments outside their per-service gates, so the withdrawn one
                # detaches and the new one adopts the released row on its next run (one cycle later
                # at worst). letsencrypt does NOT release: certbot-new exits before the legacy
                # import when no service uses LE, sync derives its services from the certbot cache
                # rather than AUTO_LETS_ENCRYPT, and the lineage survives unless
                # LETS_ENCRYPT_CLEAR_OLD_CERTS=yes -- an LE-held name therefore stays wedged (the
                # pre-takeover behaviour, unchanged here).
                candidate = session.execute(
                    select(Resources, Certificates)
                    .join(Certificates, Certificates.resource_id == Resources.id)
                    .where(Resources.type == "certificate", Resources.name == name)
                    .limit(1)
                ).first()
                if candidate and _load_json(candidate[1].renewal_metadata, {}).get("managed_by"):
                    holders = session.scalars(select(ResourceAttachments.service_id).where(ResourceAttachments.resource_id == candidate[0].id)).all()
                    if holders:
                        # The job below only logs "already exists", which says nothing about WHO
                        # holds the name. Name the holder so a daily error is actionable.
                        holder_list = ", ".join(sorted(holders))
                        self.logger.warning(f"Certificate {name} cannot be imported by {source}: still held by {candidate[1].source} for {holder_list}")
                    else:
                        self.logger.warning(f"Certificate {name} taken over by {source} (was {candidate[1].source})")
                        existing = candidate
                        taken_over = True

        if fingerprint_match:
            fingerprint_source = fingerprint_match[1].source
            if fingerprint_source != source:
                return (
                    f"Certificate fingerprint is already owned by {fingerprint_source}; "
                    f"remove that inventory certificate before importing it through {source}",
                    None,
                )
            existing = fingerprint_match
            # The fingerprint-matched row is same-source: what follows is a refresh, not the
            # takeover the name-candidate branch may have flagged just above.
            taken_over = False

        if fingerprint_match and source != "letsencrypt":
            fingerprint_id = fingerprint_match[0].id
            for service_id in service_ids:
                if error := self.attach_certificate(fingerprint_id, service_id, primary=True):
                    return error, None
            return "", fingerprint_id

        if not existing:
            return self.create_certificate(deduplicate=True, **kwargs)

        resource, certificate = existing
        material_changed = certificate.fingerprint != parsed["fingerprint"]
        if material_changed:
            try:
                ciphertext, nonce, key_id = encrypt_private_key(private_key_pem, resource.id, self._keyring_values())
            except ValueError as exc:
                return str(exc), None
        with write_session(self, RESOURCE_LOCK_ERROR) as session:
            resource = session.get(Resources, resource.id)
            certificate = session.get(Certificates, certificate.resource_id)
            if resource is None or certificate is None:
                return "Certificate disappeared during import", None
            now = datetime.now(timezone.utc)
            metadata = dict(kwargs.get("renewal_metadata") or {})
            if source == "letsencrypt":
                metadata["cert_name"] = str(metadata.get("cert_name") or name)
                metadata["managed_by"] = "letsencrypt"
            if service_ids:
                metadata["service_ids"] = service_ids

            certificate.source = source
            if taken_over:
                # Takeover ONLY. The description is a provider-written label ("Managed by the
                # self-signed certificate provider"), so leaving the old provider's copy under the
                # new source is simply wrong. On a same-source refresh it must NOT be rewritten:
                # `update_certificate` lets an operator edit this field, and a daily job run would
                # silently revert their edit.
                resource.description = self._empty_if_none(kwargs.get("description"))
            metadata_json = _json_object(metadata)
            metadata_changed = certificate.renewal_metadata != metadata_json
            certificate.renewal_metadata = metadata_json
            if material_changed:
                certificate.certificate_pem = parsed["certificate_pem"]
                certificate.private_key_ciphertext = ciphertext
                certificate.private_key_nonce = nonce
                certificate.private_key_key_id = key_id
                certificate.common_name = parsed["common_name"]
                certificate.sans = dumps(parsed["sans"], separators=(",", ":"))
                certificate.issuer = parsed["issuer"]
                certificate.serial_number = parsed["serial_number"]
                certificate.fingerprint = parsed["fingerprint"]
                certificate.key_type = parsed["key_type"]
                certificate.valid_from = parsed["valid_from"]
                certificate.valid_to = parsed["valid_to"]
                certificate.last_renewal = now
                certificate.next_renewal = _next_renewal(parsed["valid_from"], parsed["valid_to"])
                certificate.last_error = ""
                certificate.revoked = False
                certificate.revoked_at = None
            if material_changed or metadata_changed or taken_over:
                resource.last_update = now
            try:
                self._flag_certificates_changed(session)
                session.commit()
            except BaseException as exc:
                if lock_refused(exc):
                    raise
                return f"An error occurred while importing certificate: {exc}", None
        for service_id in service_ids:
            if error := self.attach_certificate(resource.id, service_id, primary=True):
                return error, None
        return "", resource.id

    def import_legacy_certbot_certificates(self) -> Dict[str, Any]:
        """Import current certbot DB caches without writing plaintext keys to disk."""
        if self.readonly:
            return {"imported": 0, "unchanged": 0, "errors": []}

        cache_files = []
        for job_name in ("certbot-new", "certbot-renew"):
            cache_files.extend(self.get_jobs_cache_files(with_data=True, job_name=job_name))
        cache_files.sort(key=lambda item: str(item.get("last_update") or ""))
        known_services = {service["id"] for service in self.get_services(with_drafts=True)}
        summary: Dict[str, Any] = {"imported": 0, "unchanged": 0, "errors": []}
        managed_services: List[str] = []
        for cache_file in cache_files:
            if not cache_file["file_name"].startswith("folder:") or not cache_file["file_name"].endswith(".tgz"):
                continue
            try:
                records = read_certbot_cache(cache_file["data"])
            except (OSError, TarError, ValueError) as exc:
                summary["errors"].append(str(exc))
                continue
            for record in records:
                try:
                    parsed = parse_certificate(record["certificate_pem"])
                except (TypeError, ValueError) as exc:
                    summary["errors"].append(f"{record['name']}: {exc}")
                    continue
                names = {record["name"], parsed["common_name"], *parsed["sans"]}
                service_ids = sorted(known_services.intersection(names))
                previous = self.get_certificates(search=record["name"], source="letsencrypt", limit=500)["items"]
                previous_fingerprints = {item["fingerprint"] for item in previous if item["name"] == record["name"]}
                metadata = dict(record["renewal_metadata"])
                metadata["cert_name"] = record["name"]
                metadata["managed_by"] = "letsencrypt"
                metadata["cache_checksum"] = cache_file.get("checksum") or ""
                error, _ = self.import_certificate(
                    name=record["name"],
                    description="Imported from the legacy certbot cache",
                    source="letsencrypt",
                    certificate_pem=record["certificate_pem"],
                    private_key_pem=record["private_key_pem"],
                    service_ids=service_ids,
                    primary=True,
                    renewal_metadata=metadata,
                )
                if error:
                    summary["errors"].append(f"{record['name']}: {error}")
                    continue

                managed_services.extend(service_ids)
                if parsed["fingerprint"] in previous_fingerprints:
                    summary["unchanged"] += 1
                else:
                    summary["imported"] += 1

        # Only reconcile when the cache actually told us something. An empty read is just as
        # likely to be a transient failure as a genuine withdrawal, and detaching every
        # Let's Encrypt certificate on a bad read would stop serving them.
        if cache_files:
            if error := self.sync_managed_attachments("letsencrypt", managed_services):
                summary["errors"].append(error)
        return summary

    @refuses_on_lock_loss
    def update_certificate(
        self,
        resource_id: str,
        *,
        name: Optional[str] = None,
        description: Optional[str] = None,
        renewal_metadata: Optional[dict] = None,
        last_error: Optional[str] = None,
    ) -> str:
        with write_session(self, RESOURCE_LOCK_ERROR) as session:
            if self.readonly:
                return "The database is read-only, the changes will not be saved"
            row = session.execute(
                select(Resources, Certificates).join(Certificates, Certificates.resource_id == Resources.id).where(Resources.id == resource_id).limit(1)
            ).first()
            if not row:
                return "Certificate not found"
            resource, certificate = row
            if name is not None:
                normalized = name.strip()
                if not normalized:
                    return "Certificate name is required"
                duplicate = session.execute(
                    select(Resources.id).where(Resources.type == "certificate", Resources.name == normalized, Resources.id != resource_id).limit(1)
                ).first()
                if duplicate:
                    return f"Certificate name {normalized} already exists"
                resource.name = normalized
            if description is not None:
                resource.description = description
            if renewal_metadata is not None:
                current_metadata = _load_json(certificate.renewal_metadata, {})
                updated_metadata = {key: value for key, value in renewal_metadata.items() if key not in CERTIFICATE_PROVIDER_METADATA_KEYS}
                for key in CERTIFICATE_PROVIDER_METADATA_KEYS:
                    if key in current_metadata:
                        updated_metadata[key] = current_metadata[key]
                certificate.renewal_metadata = _json_object(updated_metadata)
            if last_error is not None:
                certificate.last_error = last_error
            resource.last_update = datetime.now(timezone.utc)
            try:
                session.commit()
            except BaseException as exc:
                if lock_refused(exc):
                    raise
                return f"An error occurred while updating certificate: {exc}"
        return ""

    @refuses_on_lock_loss
    def delete_certificate(self, resource_id: str) -> str:
        with write_session(self, RESOURCE_LOCK_ERROR) as session:
            if self.readonly:
                return "The database is read-only, the changes will not be saved"
            # Lock before the attachment check below, which must read what the last attach committed.
            if error := begin_resource_write(session) or lock_resource(session, resource_id, "certificate", "Certificate not found"):
                return error
            resource = session.get(Resources, resource_id)
            if resource is None or resource.type != "certificate":
                return "Certificate not found"
            certificate = session.get(Certificates, resource_id)
            metadata = _load_json(certificate.renewal_metadata, {}) if certificate is not None else {}
            managed = certificate is not None and (certificate.source == "letsencrypt" or metadata.get("managed_by") or metadata.get("legacy") is True)
            if managed:
                # `service_ids` is the durable record a provider import writes (protected from
                # `update_certificate`'s renewal_metadata merge, see CERTIFICATE_PROVIDER_METADATA_KEYS):
                # the services this certificate was actually issued for, independent of whatever
                # ResourceAttachments rows exist right now. `delete_service_rows` removes a deleted
                # service's attachment rows but never touches this metadata, so once every recorded
                # service is gone the certificate is a genuine orphan -- nothing will ever refresh or
                # reattach it again. An empty/absent list (a hand-crafted or multi-service legacy
                # entry with nothing recorded) is not evidence of anything and stays protected; a list
                # with even one surviving service means the certificate may just have been detached
                # from it deliberately while other services still use it, which stays protected too.
                recorded_service_ids = metadata.get("service_ids") or []
                orphaned = bool(recorded_service_ids) and not session.execute(select(Services.id).where(Services.id.in_(recorded_service_ids)).limit(1)).first()
                if not orphaned:
                    return "Managed certificates cannot be deleted from inventory; disable the provider and remove its source cache instead"
            if session.execute(select(ResourceAttachments.id).where(ResourceAttachments.resource_id == resource_id).limit(1)).first():
                return "Certificate is attached to a service"
            session.delete(resource)
            try:
                session.commit()
            except BaseException as exc:
                if lock_refused(exc):
                    raise
                return f"An error occurred while deleting certificate: {exc}"
        return ""

    @refuses_on_lock_loss
    def attach_certificate(self, resource_id: str, service_id: str, *, primary: bool = True) -> str:
        with write_session(self, RESOURCE_LOCK_ERROR) as session:
            if self.readonly:
                return "The database is read-only, the changes will not be saved"
            if error := begin_resource_write(session):
                return error
            service = session.execute(select(Services).where(Services.id == service_id).with_for_update()).scalar_one_or_none()
            # The certificate row comes second: delete_certificate locks it alone, so a delete that
            # passed its attachment check either finishes before this attach or finds it committed.
            if error := lock_resource(session, resource_id, "certificate", "Certificate not found"):
                return error
            if service is None:
                return "Service not found"
            attachment = session.execute(
                select(ResourceAttachments).where(ResourceAttachments.resource_id == resource_id, ResourceAttachments.service_id == service_id).limit(1)
            ).scalar_one_or_none()
            if primary:
                clear_primary(session, service_id)
            if attachment:
                attachment.is_primary = primary
            else:
                session.add(
                    ResourceAttachments(
                        resource_id=resource_id,
                        service_id=service_id,
                        is_primary=primary,
                        creation_date=datetime.now(timezone.utc),
                    )
                )
            try:
                self._flag_certificates_changed(session)
                session.commit()
            except BaseException as exc:
                if lock_refused(exc):
                    raise
                return f"An error occurred while attaching certificate: {exc}"
        return ""

    @refuses_on_lock_loss
    def detach_certificate(self, resource_id: str, service_id: str) -> str:
        with write_session(self, RESOURCE_LOCK_ERROR) as session:
            if self.readonly:
                return "The database is read-only, the changes will not be saved"
            result = session.execute(
                delete(ResourceAttachments).where(ResourceAttachments.resource_id == resource_id, ResourceAttachments.service_id == service_id),
                execution_options={"synchronize_session": False},
            )
            if not result.rowcount:
                return "Certificate attachment not found"
            try:
                self._flag_certificates_changed(session)
                session.commit()
            except BaseException as exc:
                if lock_refused(exc):
                    raise
                return f"An error occurred while detaching certificate: {exc}"
        return ""

    @refuses_on_lock_loss
    def sync_managed_attachments(self, source: str, service_ids: List[str]) -> str:
        """Make the attachments ``source`` *manages* exactly ``service_ids``.

        Provider jobs call this with the services they still cover. Without it, turning a
        provider off for a service would leave its attachment behind and deploy-certificates
        would keep serving material the operator has just disabled — the inventory would
        outlive the setting that created it.

        Only rows the provider itself created are considered, identified by the ``managed_by``
        marker its import writes. Matching on the source alone would be destructive: a
        certificate uploaded by hand carries ``source="customcert"`` too, so the custom
        provider's own run would silently detach the operator's manual assignment.
        """
        if self.readonly:
            return "The database is read-only, the changes will not be saved"

        keep = {service_id.strip() for service_id in service_ids if service_id.strip()}
        with write_session(self, RESOURCE_LOCK_ERROR) as session:
            rows = session.execute(
                select(ResourceAttachments.id, ResourceAttachments.service_id, Certificates.renewal_metadata)
                .join(Certificates, Certificates.resource_id == ResourceAttachments.resource_id)
                .where(Certificates.source == source)
            ).all()
            stale = [
                attachment_id
                for attachment_id, service_id, renewal_metadata in rows
                if service_id not in keep and _load_json(renewal_metadata, {}).get("managed_by") == source
            ]
            if not stale:
                return ""

            # Lock the attachment rows in id order, as `clear_primary` does for every row of a service: two
            # writers that each hold one of two rows of one service and want the other would otherwise deadlock.
            session.execute(select(ResourceAttachments.id).where(ResourceAttachments.id.in_(stale)).order_by(ResourceAttachments.id).with_for_update())
            session.execute(delete(ResourceAttachments).where(ResourceAttachments.id.in_(stale)), execution_options={"synchronize_session": False})
            try:
                self._flag_certificates_changed(session)
                session.commit()
            except BaseException as exc:
                if lock_refused(exc):
                    raise
                return f"An error occurred while syncing {source} attachments: {exc}"
        return ""

    def get_certificate_public_data(self, resource_id: str, part: str) -> Optional[bytes]:
        with self._db_session() as session:
            certificate_pem = session.execute(select(Certificates.certificate_pem).where(Certificates.resource_id == resource_id)).scalar_one_or_none()
        if certificate_pem is None:
            return None
        parsed = parse_certificate(certificate_pem.encode())
        return parsed["leaf_pem"] if part == "leaf" else certificate_pem.encode()

    @refuses_on_lock_loss
    def renew_self_signed_certificate(self, resource_id: str, *, valid_days: int = 365) -> str:
        # Outside the session on purpose -- see get_deployable_certificates: `_keyring_values`
        # can open a session of its own, and `_db_session` is not reentrant. Nested here it
        # detached `certificate`, and the `certificate.resource` lazy load below then raised
        # DetachedInstanceError, failing the job that clears `certificates_changed`.
        keyring = self._keyring_values()
        with write_session(self, RESOURCE_LOCK_ERROR) as session:
            if self.readonly:
                return "The database is read-only, the changes will not be saved"
            # Parent row before the certificate row below: delete_certificate holds the parent while it removes the child.
            if error := begin_resource_write(session) or lock_resource(session, resource_id, "certificate", "Certificate not found"):
                return error
            certificate = session.get(Certificates, resource_id)
            if certificate is None:
                return "Certificate not found"
            if certificate.source != "selfsigned":
                return "Only self-signed certificates can be renewed locally"
            try:
                private_key = decrypt_private_key(
                    certificate.private_key_ciphertext,
                    certificate.private_key_nonce,
                    certificate.private_key_key_id,
                    resource_id,
                    keyring,
                )
                renewed_pem = renew_self_signed(certificate.certificate_pem.encode(), private_key, valid_days=valid_days)
                parsed = parse_certificate(renewed_pem, private_key)
            except (TypeError, ValueError, InvalidTag) as exc:
                certificate.last_error = str(exc) or exc.__class__.__name__
                session.commit()
                return certificate.last_error
            now = datetime.now(timezone.utc)
            certificate.certificate_pem = parsed["certificate_pem"]
            certificate.serial_number = parsed["serial_number"]
            certificate.fingerprint = parsed["fingerprint"]
            certificate.valid_from = parsed["valid_from"]
            certificate.valid_to = parsed["valid_to"]
            certificate.last_renewal = now
            certificate.next_renewal = _next_renewal(parsed["valid_from"], parsed["valid_to"])
            certificate.last_error = ""
            certificate.revoked = False
            certificate.revoked_at = None
            certificate.resource.last_update = now
            try:
                self._flag_certificates_changed(session)
                session.commit()
            except BaseException as exc:
                if lock_refused(exc):
                    raise
                return f"An error occurred while renewing certificate: {exc}"
        return ""

    @refuses_on_lock_loss
    def revoke_certificate(self, resource_id: str) -> str:
        with write_session(self, RESOURCE_LOCK_ERROR) as session:
            if self.readonly:
                return "The database is read-only, the changes will not be saved"
            # Parent row first, as in renew_self_signed_certificate: reading `certificate.resource` after changing the
            # certificate flushes the child UPDATE ahead of the parent one.
            if error := begin_resource_write(session) or lock_resource(session, resource_id, "certificate", "Certificate not found"):
                return error
            certificate = session.get(Certificates, resource_id)
            if certificate is None:
                return "Certificate not found"
            if certificate.source == "letsencrypt":
                return "ACME certificate revocation must be performed by the certificate worker"
            now = datetime.now(timezone.utc)
            certificate.revoked = True
            certificate.revoked_at = now
            certificate.resource.last_update = now
            try:
                self._flag_certificates_changed(session)
                session.commit()
            except BaseException as exc:
                if lock_refused(exc):
                    raise
                return f"An error occurred while revoking certificate: {exc}"
        return ""

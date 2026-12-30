#!/usr/bin/env python3
from contextlib import suppress
from datetime import datetime
from sys import argv
from typing import Any, Dict, List, Optional, Sequence, Union

from sqlalchemy import bindparam, case, delete, func, or_, select, update

from common_utils import is_sensitive_job_cache_file  # type: ignore
from model import Jobs, Jobs_cache, Jobs_runs  # type: ignore

from .blobs import blob_load, blob_store, blob_sweep
from .common import DatabaseMixinBase

# 4 KiB, well under the 64 KiB TEXT of MySQL/MariaDB (the tightest of the four engines): a
# judgement call, not an engine limit. A job run records why it failed, it is not a log store.
JOB_RUN_ERROR_MAX_LENGTH = 4096


class DatabaseJobsMixin(DatabaseMixinBase):
    """Job runs and job cache management."""

    def add_job_run(
        self,
        job_name: str,
        success: bool,
        start_date: datetime,
        end_date: Optional[datetime] = None,
        error: Optional[str] = None,
        *,
        run_id_out: Optional[List[tuple]] = None,
    ) -> str:
        """Add a job run. ``error`` is the failure message, if the caller could observe one.

        The return value is the error string (``""`` on success) for every caller. A caller that needs to find the row again
        (``update_job_run_error``) passes an empty list as ``run_id_out`` and gets one reference appended once the row is committed: ``(id, job_name,
        start_date, end_date)`` as the database stores them, read back inside the insert transaction. The caller hands it back as is, and never builds one.
        """
        with self._db_session() as session:
            if self.readonly:
                return "The database is read-only, the changes will not be saved"

            # MySQL/MariaDB TEXT tops out at 64 KiB and rejects (strict mode) or truncates anything
            # longer, so a traceback-sized message would fail the insert on those engines only. A
            # job run is not a log store; the first 4 KiB is the part an operator reads anyway.
            if error and len(error) > JOB_RUN_ERROR_MAX_LENGTH:
                error = error[: JOB_RUN_ERROR_MAX_LENGTH - 3] + "..."

            end_date = end_date or datetime.now().astimezone()

            def new_run() -> Jobs_runs:
                return Jobs_runs(job_name=job_name, success=success, start_date=start_date, end_date=end_date, error=error or None)

            run = new_run()
            session.add(run)

            reference = None
            try:
                if run_id_out is not None:
                    # Read back from the database INSIDE the insert transaction. Both session factories use expire_on_commit=False, so the attributes of the
                    # row after the commit are the caller's own values and cost no statement, while the engine may have rounded the datetimes (MariaDB/MySQL
                    # DATETIME without fractional seconds). Not after the commit either: that read can land on a row that took a freed id (SQLite).
                    try:
                        session.flush()
                        session.refresh(run, ["id", "job_name", "start_date", "end_date"])
                        reference = (run.id, run.job_name, run.start_date, run.end_date)
                    except Exception:
                        # No reference, but the run is still to be written. A failed statement can leave the transaction unusable (PostgreSQL), so the insert
                        # starts again on a clean one.
                        reference = None
                        session.rollback()
                        run = new_run()
                        session.add(run)
                session.commit()
            except BaseException as e:
                return str(e)
            # Handed out only once the commit succeeded: a reference to a row that was not written points at nothing, or at another row.
            if run_id_out is not None and reference is not None:
                run_id_out.append(reference)
        return ""

    def update_job_run_error(self, run: tuple, error: str, success: bool = True) -> str:
        """Set the reason of a SUCCESSFUL run (or, with ``success=False``, of a FAILED one) that was written earlier, found by the reference ``add_job_run(..., run_id_out=...)`` handed out.

        For a reason that only exists after the row was written: the worker's cache round runs after the run row of the job that asked for it. By that row,
        never "the latest run of that job": a newer dispatch of the same job can have written its own row meanwhile. The id alone is not enough either: the
        run history can be deleted while the round waits (plugin update, excess-runs cleanup) and SQLite gives a freed id to the next row, so the job name and
        both timestamps must match too, and so must the kind of row (``success``): a failed run is only reached when the caller says it means one (the notice of a cache round that followed an
        exit-3 job, which is appended to the failure and replaces nothing). The row keeps its kind: only ``error`` changes. Returns ``""`` or an error
        string, like every mutator here.
        """
        run_id, job_name, start_date, end_date = run
        with self._db_session() as session:
            if self.readonly:
                return "The database is read-only, the changes will not be saved"

            if error and len(error) > JOB_RUN_ERROR_MAX_LENGTH:
                error = error[: JOB_RUN_ERROR_MAX_LENGTH - 3] + "..."

            try:
                updated = session.execute(
                    update(Jobs_runs)
                    .where(
                        Jobs_runs.id == run_id,
                        Jobs_runs.job_name == job_name,
                        Jobs_runs.start_date == start_date,
                        Jobs_runs.end_date == end_date,
                        Jobs_runs.success.is_(success),
                    )
                    .values({Jobs_runs.error: error or None}),
                    execution_options={"synchronize_session": False},
                ).rowcount
                session.commit()
            except BaseException as e:
                with suppress(Exception):
                    session.rollback()
                return str(e)
        return "" if updated else f"There is no {'successful' if success else 'failed'} run of {job_name} with id {run_id} to update"

    def clear_deferred_job_runs(self, *reason_prefixes: str, before: datetime) -> str:
        """Drop a ``deferred:`` marker that a later push has since made false.

        The debt a deferred job leaves behind is fleet-global (one broker key for the whole fleet);
        the marker that renders the UI's "Deferred" pill is per-job, and lives on the run row. So a
        run that carries an earlier job's push settles the debt for everyone and leaves that job
        reading "reload deferred" for the life of the scheduler -- an ``every: once`` job
        (``crowdsec-conf``, ``certbot-new``) never runs again to overwrite its own row.

        ``reason_prefixes`` is the caller's promise about what its push actually answered, so a job
        that deferred on its own precondition (``push-configs``: every instance down) keeps its
        pill: its reason does not start with one of them. ``before`` is the same guard the caller's
        own compare-and-set is -- a run that recorded its deferral while the tar was being built
        wrote files that push did not carry, and clearing its marker would claim a delivery that
        has not happened. Only rows that ended at or before ``before`` are touched.
        """
        if not reason_prefixes:
            return ""

        with self._db_session() as session:
            if self.readonly:
                return "The database is read-only, the changes will not be saved"

            session.execute(
                update(Jobs_runs)
                .where(
                    Jobs_runs.success.is_(True),
                    Jobs_runs.end_date <= before,
                    # autoescape: a reason string is prose, and an unescaped `_` in one would silently
                    # widen the LIKE into a wildcard match on a neighbouring reason.
                    or_(*(Jobs_runs.error.startswith(prefix, autoescape=True) for prefix in reason_prefixes)),
                )
                .values({Jobs_runs.error: None}),
                execution_options={"synchronize_session": False},
            )

            try:
                session.commit()
            except BaseException as e:
                return str(e)
        return ""

    def cleanup_jobs_runs_excess(self, max_runs: int) -> str:
        """Remove excess jobs runs."""
        result = 0
        with self._db_session() as session:
            rows_count = session.scalar(select(func.count()).select_from(Jobs_runs))
            if rows_count > max_runs:
                records_to_delete = session.execute(select(Jobs_runs.id).order_by(Jobs_runs.end_date.asc()).limit(rows_count - max_runs)).all()
                ids_to_delete = [record.id for record in records_to_delete]
                if ids_to_delete:
                    # Per-primary-key deletes avoid MariaDB snapshot conflicts from concurrent inserts.
                    table = Jobs_runs.__table__
                    result = session.execute(
                        table.delete().where(table.c.id == bindparam("delete_id")), [{"delete_id": record_id} for record_id in ids_to_delete]
                    ).rowcount

                try:
                    session.commit()
                except BaseException as e:
                    return str(e)
        return f"Removed {result} excess jobs runs"

    def delete_job_cache(self, file_name: str, *, job_name: Optional[str] = None, service_id: Optional[str] = None, allow_sensitive: bool = False) -> str:
        """Delete the cache rows a name matches. A sensitive row (`is_sensitive_job_cache_file`) is refused unless `allow_sensitive`."""
        job_name = job_name or argv[0].replace(".py", "")
        filters = {"file_name": file_name, "service_id": service_id or None}
        if job_name:
            filters["job_name"] = job_name

        with self._db_session() as session:
            if self.readonly:
                return "The database is read-only, the changes will not be saved"

            try:
                # The DELETE belongs inside the try, not just the COMMIT. This method documents a
                # string return, and every caller reads it that way -- api/routers/cache.py:152
                # aggregates it into a per-file error list. A statement-level failure (missing
                # table, dead connection) raised straight past all of them: the API purge 500s the
                # whole batch instead of reporting one file, and push-configs aborted the entire
                # configuration push over a cache row.
                if allow_sensitive:
                    targets = [filters]
                else:
                    # The lookup follows the database collation, so it can match rows the caller did not spell: decide on the
                    # stored names, then delete exactly the rows that were checked, by id and name.
                    targets = []
                    for row in session.execute(select(Jobs_cache.id, Jobs_cache.file_name, Jobs_cache.job_name).filter_by(**filters)).all():
                        plugin_id = session.scalar(select(Jobs.plugin_id).filter_by(name=row.job_name)) or ""
                        if is_sensitive_job_cache_file(row.file_name, plugin_id, row.job_name):
                            return "restricted to administrators"
                        targets.append({"id": row.id, "file_name": row.file_name, "job_name": row.job_name})
                for target in targets:
                    session.execute(delete(Jobs_cache).filter_by(**target), execution_options={"synchronize_session": False})
                blob_sweep(session)
                session.commit()
            except BaseException as e:
                # Swallowing the error here means _db_session never sees it and never rolls back,
                # and it yields a SCOPED session whose failed transaction would then poison every
                # later query made through it. Roll back or the next caller pays for this one.
                with suppress(Exception):
                    session.rollback()
                return str(e)

        return ""

    def upsert_job_cache(
        self,
        service_id: Optional[str],
        file_name: str,
        data: bytes,
        *,
        job_name: Optional[str] = None,
        checksum: Optional[str] = None,
    ) -> str:
        """Update the plugin cache in the database"""
        job_name = job_name or argv[0].replace(".py", "")
        service_id = service_id or None
        with self._db_session() as session:
            if self.readonly:
                return "The database is read-only, the changes will not be saved"

            cache = session.scalars(select(Jobs_cache).filter_by(job_name=job_name, service_id=service_id, file_name=file_name).limit(1)).first()

            try:
                if not cache:
                    cache = Jobs_cache(
                        job_name=job_name,
                        service_id=service_id,
                        file_name=file_name,
                        data=b"",
                        last_update=datetime.now().astimezone(),
                        checksum=checksum,
                    )
                    session.add(cache)
                    # Flushed empty first: a chunked blob is keyed by the row id, which only exists now.
                    session.flush()
                    cache.data = blob_store(session, f"bw_jobs_cache:{cache.id}", data)
                else:
                    if checksum is None or cache.checksum != checksum:
                        cache.data = blob_store(session, f"bw_jobs_cache:{cache.id}", data)
                        cache.last_update = datetime.now().astimezone()
                        cache.checksum = checksum
                    else:
                        # Data unchanged — refresh timestamp to reset expiry window
                        cache.last_update = datetime.now().astimezone()

                session.commit()
            except BaseException as e:
                # The chunk inserts run before the commit now, so a failure here leaves a failed
                # transaction on the scoped session: roll back, as delete_job_cache does.
                with suppress(Exception):
                    session.rollback()
                return str(e)

        return ""

    def upsert_job_caches(self, entries: List[Dict[str, Any]], *, deletions: Sequence[Dict[str, Any]] = ()) -> str:
        """Save and delete cache rows in one transaction, or roll back the whole set.

        An entry carries `job_name`, `service_id`, `file_name`, `data` and `checksum`, a deletion the first three. Ported from dev: a certificate and its
        key are stored by one call, so no reader and no killed process sees the new one next to the old other."""
        if not entries and not deletions:
            return ""
        if self.readonly:
            return "The database is read-only, the changes will not be saved"

        # A malformed caller is not a database outage: refuse it by name, before any write.
        for entry in entries:
            if missing := {"job_name", "service_id", "file_name", "data", "checksum"}.difference(entry):
                return f"Malformed job cache entry, missing {', '.join(sorted(missing))}"
        for entry in deletions:
            if missing := {"job_name", "service_id", "file_name"}.difference(entry):
                return f"Malformed job cache deletion, missing {', '.join(sorted(missing))}"

        with self._db_session() as session:
            try:
                for entry in entries:
                    key = {"job_name": entry["job_name"], "service_id": entry["service_id"] or None, "file_name": entry["file_name"]}
                    cache = session.scalars(select(Jobs_cache).filter_by(**key).limit(1)).first()
                    if not cache:
                        # Flushed empty first: a chunked blob is keyed by the row id, which only exists now.
                        cache = Jobs_cache(**key, data=b"", checksum=entry["checksum"])
                        session.add(cache)
                        session.flush()
                        cache.data = blob_store(session, f"bw_jobs_cache:{cache.id}", entry["data"])
                    elif entry["checksum"] is None or cache.checksum != entry["checksum"]:
                        cache.data = blob_store(session, f"bw_jobs_cache:{cache.id}", entry["data"])
                        cache.checksum = entry["checksum"]
                    # Unchanged data still refreshes the expiry window.
                    cache.last_update = datetime.now().astimezone()
                for entry in deletions:
                    key = {"job_name": entry["job_name"], "service_id": entry["service_id"] or None, "file_name": entry["file_name"]}
                    session.execute(delete(Jobs_cache).filter_by(**key), execution_options={"synchronize_session": False})
                blob_sweep(session)
                session.commit()
            except BaseException as e:
                # Roll back, or the scoped session carries a failed transaction into the next caller. The driver's message can hold the payload.
                with suppress(Exception):
                    session.rollback()
                self.logger.error(f"Failed to save job caches ({type(e).__name__})")
                return "An error occurred while saving job caches"

        return ""

    def get_jobs(self) -> Dict[str, Dict[str, Any]]:
        """Get jobs."""
        with self._db_session() as session:
            return {
                job.name: {
                    "plugin_id": job.plugin_id,
                    "every": job.every,
                    "reload": job.reload,
                    "async": job.run_async,
                    "history": [
                        {
                            "start_date": job_run.start_date.astimezone().isoformat(),
                            "end_date": job_run.end_date.astimezone().isoformat(),
                            "success": job_run.success,
                            "error": job_run.error,
                        }
                        for job_run in session.execute(
                            select(Jobs_runs.success, Jobs_runs.start_date, Jobs_runs.end_date, Jobs_runs.error)
                            .filter_by(job_name=job.name)
                            .order_by(Jobs_runs.end_date.desc())
                            .limit(10)
                        )
                    ],
                    "cache": [
                        {
                            "service_id": cache.service_id,
                            "file_name": cache.file_name,
                            "last_update": cache.last_update.strftime("%Y/%m/%d, %H:%M:%S %Z") if cache.last_update else "Never",
                            "checksum": cache.checksum,
                        }
                        for cache in session.execute(
                            select(Jobs_cache.service_id, Jobs_cache.file_name, Jobs_cache.last_update, Jobs_cache.checksum).filter_by(job_name=job.name)
                        )
                    ],
                }
                for job in session.execute(select(Jobs.name, Jobs.plugin_id, Jobs.every, Jobs.reload, Jobs.run_async)).all()
            }

    def get_last_job_run(self, job_name: str) -> Optional[Dict[str, Any]]:
        """Get the newest run for a job."""
        with self._db_session() as session:
            job_run = session.execute(
                select(Jobs_runs.success, Jobs_runs.start_date, Jobs_runs.end_date, Jobs_runs.error)
                .filter_by(job_name=job_name)
                .order_by(Jobs_runs.end_date.desc())
                .limit(1)
            ).first()

        if job_run is None:
            return None
        return {
            "success": job_run.success,
            "start_date": job_run.start_date.astimezone().isoformat(),
            "end_date": job_run.end_date.astimezone().isoformat(),
            "error": job_run.error,
        }

    def get_job_cache_file(
        self, job_name: str, file_name: str, *, service_id: str = "", plugin_id: str = "", with_info: bool = False, with_data: bool = True
    ) -> Optional[Union[Dict[str, Any], bytes]]:
        """Get job cache file."""
        entities = []
        if with_info:
            entities.extend([Jobs_cache.last_update, Jobs_cache.checksum, Jobs_cache.file_name, Jobs_cache.job_name])
        if with_data:
            entities.extend([Jobs_cache.id, Jobs_cache.data])

        filters = {"job_name": job_name, "file_name": file_name, "service_id": service_id or None}

        stored_plugin_id = ""
        with self._db_session() as session:
            job = None
            if plugin_id:
                job = session.scalars(select(Jobs).filter_by(name=job_name, plugin_id=plugin_id).limit(1)).first()
                if not job:
                    return None
            data = session.execute(select(*entities).filter_by(**filters).limit(1)).first()
            if data and with_info:
                # The filters above follow the database collation (MariaDB/MySQL: case-insensitive, trailing spaces ignored),
                # so the caller's spelling may differ from what is stored. Hand back the stored names for access decisions.
                stored_plugin_id = job.plugin_id if job else session.scalar(select(Jobs.plugin_id).filter_by(name=data.job_name).limit(1)) or ""
            blob = None
            if data and with_data:
                # Resolved inside the session: a chunked blob is read back from bw_blob_chunks.
                blob = blob_load(
                    session,
                    f"bw_jobs_cache:{data.id}",
                    data.data,
                    self.logger,
                    lambda: session.scalar(select(Jobs_cache.data).filter_by(id=data.id)),
                )

        if not data:
            return None
        elif with_data and not with_info:
            return blob

        ret_data = {}
        if with_info:
            ret_data["last_update"] = data.last_update.timestamp() if data.last_update is not None else "Never"
            ret_data["checksum"] = data.checksum
            ret_data["file_name"] = data.file_name
            ret_data["job_name"] = data.job_name
            ret_data["plugin_id"] = stored_plugin_id
        if with_data:
            ret_data["data"] = blob
        return ret_data

    def get_jobs_cache_files(self, *, with_data: bool = True, job_name: str = "", plugin_id: str = "", data_job_name: str = "") -> List[Dict[str, Any]]:
        """Get filtered cache rows; data_job_name keeps sibling metadata without their blobs."""
        with self._db_session() as session:
            entities = [Jobs_cache.job_name, Jobs_cache.service_id, Jobs_cache.file_name, Jobs_cache.last_update, Jobs_cache.checksum, Jobs.plugin_id]
            if with_data:
                # Paired files share one read; sibling rows are needed only for their paths.
                data = Jobs_cache.data if not data_job_name else case((Jobs_cache.job_name == data_job_name, Jobs_cache.data), else_=None)
                entities.extend([Jobs_cache.id, data.label("data")])
            query = select(*entities).join(Jobs, Jobs.name == Jobs_cache.job_name)

            if job_name:
                query = query.where(Jobs_cache.job_name == job_name)
            if plugin_id:
                query = query.where(Jobs.plugin_id == plugin_id)

            cache_files = []
            # .all(): the session must not be iterated while the chunk queries of blob_load run on it.
            for cache in session.execute(query).all():
                cache_files.append(
                    {
                        "plugin_id": cache.plugin_id,
                        "job_name": cache.job_name,
                        "service_id": cache.service_id,
                        "file_name": cache.file_name,
                        "last_update": cache.last_update if cache.last_update is not None else "Never",
                        "checksum": cache.checksum,
                    }
                )
                if with_data and (not data_job_name or cache.job_name == data_job_name):
                    cache_files[-1]["data"] = blob_load(
                        session,
                        f"bw_jobs_cache:{cache.id}",
                        cache.data,
                        self.logger,
                        lambda cache_id=cache.id: session.scalar(select(Jobs_cache.data).filter_by(id=cache_id)),
                    )

            return cache_files

from datetime import datetime, timezone
from uuid import uuid4

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from job_env import accepted_job_env  # type: ignore
from job_queues import queue_for  # type: ignore

from ..celery_app import get_celery_app
from ..schemas import DispatchJobsRequest, RunJobsRequest

from ..auth.guard import guard
from ..utils import LOGGER, get_db

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.get("", dependencies=[Depends(guard)])
def list_jobs() -> JSONResponse:
    """List all jobs with their history and cache metadata."""
    jobs = get_db().get_jobs()
    return JSONResponse(status_code=200, content={"status": "success", "jobs": jobs})


@router.get("/{name}/last-run", dependencies=[Depends(guard)])
def get_last_job_run(name: str) -> JSONResponse:
    """Return the newest persisted run for one job."""
    return JSONResponse(status_code=200, content={"status": "success", "last_run": get_db().get_last_job_run(name)})


@router.post("/run", dependencies=[Depends(guard)])
def run_jobs(payload: RunJobsRequest) -> JSONResponse:
    """Trigger execution of specified jobs' plugins.

    Args:
        payload: Request containing list of jobs to run with plugin and name
    """
    plugins = [j.plugin for j in payload.jobs]

    ret = get_db().checked_changes(["config"], plugins_changes=plugins.copy(), value=True)
    if ret:
        # DB returns error string on failure
        return JSONResponse(status_code=500, content={"status": "error", "message": str(ret)})
    return JSONResponse(status_code=202, content={"status": "success", "message": "Jobs scheduled"})


@router.post("/dispatch", dependencies=[Depends(guard)])
def dispatch_jobs(payload: DispatchJobsRequest) -> JSONResponse:
    """Dispatch jobs to Celery workers for execution."""
    celery = get_celery_app()
    if celery is None:
        return JSONResponse(status_code=503, content={"status": "error", "message": "Celery broker not configured"})

    run_ids = []
    for job in payload.jobs:
        run_id = str(uuid4())
        job_payload = {
            "name": job.name,
            "plugin_id": job.plugin_id,
            "file": job.file,
            "path": job.path,
            "every": job.every,
            "reload": job.reload,
            "async": job.run_async,
            "regenerate": job.regenerate,
            "run_id": run_id,
            "dispatch_time": datetime.now(timezone.utc).isoformat(),
        }
        # The scheduler's DISABLE_CONFIGURATION_TESTING / IGNORE_FAIL_SENDING_CONFIG: the worker reads them, and it is another container.
        # Only those names with a yes/no value go on (the worker checks again); nothing else a caller sends reaches a job.
        if job_env := accepted_job_env(job.env, LOGGER, f"dispatch of {job.name}"):
            job_payload["env"] = job_env
        queue = queue_for(job.name, is_async=job.run_async)
        try:
            celery.send_task("worker.execute_job", args=[job_payload], task_id=run_id, queue=queue)
        except Exception as exc:
            return JSONResponse(status_code=502, content={"status": "error", "message": f"Failed to dispatch jobs: {exc}"})
        run_ids.append({"name": job.name, "run_id": run_id})

    # `run_id` is a log-correlation token, not a pollable handle: it is the Celery task id and
    # it prefixes every worker log line for that run (`[{run_id}] ...`), so an operator can grep
    # one dispatch out of the journal. There is deliberately no endpoint to query it — the app
    # runs with `result_backend=None`, and adding one would mean adding a result backend, which
    # puts job results back on the broker and re-couples job durability to it.
    return JSONResponse(
        status_code=202,
        content={"status": "success", "message": "Jobs dispatched", "runs": run_ids},
    )


@router.get("/queue", dependencies=[Depends(guard)])
def get_jobs_queue() -> JSONResponse:
    """Get the current state of the Celery worker queues."""
    celery = get_celery_app()
    if celery is None:
        return JSONResponse(status_code=503, content={"status": "error", "message": "Celery broker not configured"})

    inspect = celery.control.inspect(timeout=2.0)
    try:
        active = inspect.active() or {}
        scheduled = inspect.scheduled() or {}
        reserved = inspect.reserved() or {}
        stats = inspect.stats() or {}
    except Exception:
        active, scheduled, reserved, stats = {}, {}, {}, {}

    return JSONResponse(
        status_code=200,
        content={
            "status": "success",
            "active": active,
            "scheduled": scheduled,
            "reserved": reserved,
            "stats": stats,
        },
    )

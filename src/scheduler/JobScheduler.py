#!/usr/bin/env python3

import os

from glob import glob
from json import loads
from logging import Logger
from pathlib import Path
from re import compile as re_compile
from typing import Any, Dict, List, Optional, Tuple

import schedule

from sys import path as sys_path
from threading import Lock

# Add dependencies to sys.path
for deps_path in [os.path.join(os.sep, "usr", "share", "bunkerweb", *paths) for paths in (("utils",),)]:
    if deps_path not in sys_path:
        sys_path.append(deps_path)

from job_env import FORWARDED_JOB_ENV, forwarded_job_env  # type: ignore
from logger import getLogger  # type: ignore


class JobScheduler:
    """Thin scheduling orchestrator that dispatches jobs to workers via the API.

    Does NOT execute jobs locally — the API dispatches them to Celery workers.
    Retains only: job discovery from plugin.json files, schedule management,
    environment management, and dispatch calls.
    """

    # Mirrors JOBS_DAILY_TIME/JOBS_WEEKLY_DAY's "default" in src/common/settings.json — that file
    # is the source of truth (the process boundary means it can't be imported from here), keep
    # both in sync by hand.
    #: JOBS_WEEKLY_DAY accepted values — also the `schedule.every()` attribute names to dispatch to.
    __WEEKLY_DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
    __DEFAULT_DAILY_TIME = "03:00"
    __DEFAULT_WEEKLY_DAY = "sunday"
    # Waits before the retries of a failed periodic dispatch. They widen so that a broker that stays down is asked less and less,
    # and all fit inside the shortest period that is retried (hour).
    __RETRY_MINUTES = (1, 5, 15)

    def __init__(
        self,
        logger: Optional[Logger] = None,
        *,
        api_client=None,
        lock: Optional[Lock] = None,
    ):
        self.__logger = logger or getLogger("SCHEDULER.JOB_SCHEDULER")
        self.api_client = api_client
        self.__base_env = os.environ.copy()
        # The dict published as ``os.environ`` once the first config is set. See __set_env.
        self.__job_env: Optional[Dict[str, Any]] = None
        # What `_forwarded_env` last looked at, so that a value it cannot forward is reported once.
        self.__forwarded_seen: Optional[tuple] = None
        self.__lock = lock
        # Plugin jobs live on a scheduler of their own: the library's module-level run_pending() (the
        # healthcheck in main.py) would otherwise run and reschedule them ahead of run_pending()'s
        # read-only guard, and a job that could not be dispatched would wait a full period for its retry.
        self._schedule = schedule.Scheduler()
        self.__compiled_regexes = self.__compile_regexes()
        self.update_jobs()

    def __compile_regexes(self):
        """Precompile regular expressions for job validation."""
        return {
            "name": re_compile(r"^[\w.-]{1,128}$"),
            "file": re_compile(r"^[\w./-]{1,256}$"),
            "daily_time": re_compile(r"^([01]\d|2[0-3]):[0-5]\d$"),
        }

    @property
    def env(self) -> Dict[str, Any]:
        return os.environ.copy()

    @env.setter
    def env(self, env: Dict[str, Any]):
        self.__set_env(env)

    def __set_env(self, env: Dict[str, Any]) -> None:
        """Publish ``base_env | env`` as ``os.environ`` without ever changing its identity.

        Rebinding ``os.environ`` to a fresh dict is invisible to any module that did
        ``from os import environ``: that name is bound to whichever object existed when the
        module was first imported, and it keeps pointing at it forever. Three modules in this
        process do exactly that and then read the binding at run time:

            src/scheduler/main.py:190            handle_reload() builds the config-saver
                                                 subprocess env from ``environ.items()``
            src/common/db/db_methods/metadata.py:73   returns ``environ`` as the keyring source
            src/common/utils/certificate_utils.py:29  ``values = values or environ``

        So a rebind froze all three on the start-time snapshot: a service or a certificate key
        added after startup was invisible to them until the scheduler was restarted. Mutating
        the same dict instead keeps every existing binding live.

        Never ``clear()`` first. ``handle_reload`` is the SIGHUP handler (main.py:172); it runs
        in this thread between two arbitrary bytecodes and reads ``getenv("PATH")`` /
        ``getenv("DATABASE_URI")`` plus ``environ.items()`` to build that subprocess env, so
        ``os.environ`` must never be observable half-empty. Update, then prune.

        The prune loop is load-bearing, not tidying: a deleted service must lose its
        ``{service}_*`` keys, which rebinding from ``base_env`` used to do for free.

        Callers must hold the main thread with no reload in flight -- this mutates a dict other
        modules iterate directly, and a concurrent ``environ.items()`` raises RuntimeError.
        """
        new_env = self.__base_env | env
        if self.__job_env is None:
            self.__job_env = new_env
            os.environ = self.__job_env  # single atomic rebind, already fully populated
            return
        self.__job_env.update(new_env)
        for key in self.__job_env.keys() - new_env.keys():
            del self.__job_env[key]

    def update_jobs(self):
        self.__jobs = self.__get_jobs()

    def __get_jobs(self):
        jobs = {}
        plugin_files = []
        plugin_dirs = [
            os.path.join(os.sep, "usr", "share", "bunkerweb", "core", "*", "plugin.json"),
            os.path.join(os.sep, "etc", "bunkerweb", "plugins", "*", "plugin.json"),
            os.path.join(os.sep, "etc", "bunkerweb", "pro", "plugins", "*", "plugin.json"),
        ]

        for pattern in plugin_dirs:
            plugin_files.extend(glob(pattern))

        for plugin_file in plugin_files:
            plugin_name = os.path.basename(os.path.dirname(plugin_file))
            try:
                plugin_data = loads(Path(plugin_file).read_text(encoding="utf-8"))
                plugin_jobs = plugin_data.get("jobs", [])
                jobs[plugin_name] = self.__validate_jobs(plugin_jobs, plugin_name, plugin_file)
            except FileNotFoundError:
                self.__logger.warning(f"Plugin file not found: {plugin_file}")
                jobs[plugin_name] = []
            except Exception as e:
                self.__logger.warning(f"Exception while getting jobs for plugin {plugin_name}: {e}")
                jobs[plugin_name] = []

        return jobs

    def __validate_jobs(self, plugin_jobs, plugin_name, plugin_file):
        valid_jobs = []
        for job in plugin_jobs:
            if not all(k in job for k in ("name", "file", "every", "reload")):
                self.__logger.warning(f"Missing keys in job definition in plugin {plugin_name}. Required keys: name, file, every, reload. Job: {job}")
                continue

            name_valid = self.__compiled_regexes["name"].match(job["name"])
            file_valid = self.__compiled_regexes["file"].match(job["file"])
            job_file = Path(job["file"])
            jobs_path = Path(plugin_file).parent.resolve().joinpath("jobs")
            if job_file.is_absolute() or ".." in job_file.parts or not jobs_path.joinpath(job_file).resolve().is_relative_to(jobs_path):
                self.__logger.warning(f"Invalid job file '{job['file']}' in plugin {plugin_name}: must stay within the plugin jobs directory {jobs_path}")
                continue
            every_valid = job["every"] in ("once", "minute", "hour", "day", "week")
            reload_valid = isinstance(job.get("reload", False), bool)
            async_valid = isinstance(job.get("async", False), bool)
            # `regenerate` is what tells the worker that this job's output is read at RENDER time
            # (a template that inlines a downloaded list, or probes a cached certificate) and not
            # merely shipped. Optional and default False: a job that only writes material the
            # instances read directly needs a cache push, not a re-render.
            regenerate_valid = isinstance(job.get("regenerate", False), bool)

            if not all((name_valid, file_valid, every_valid, reload_valid, async_valid, regenerate_valid)):
                self.__logger.warning(f"Invalid job definition in plugin {plugin_name}. Job: {job}")
                continue

            job["path"] = os.path.dirname(plugin_file)
            valid_jobs.append(job)
        return valid_jobs

    def __daily_time(self) -> str:
        """Read JOBS_DAILY_TIME the same way other env-backed settings are read (os.getenv); fall back on invalid/missing."""
        value = os.getenv("JOBS_DAILY_TIME", self.__DEFAULT_DAILY_TIME).strip()
        if self.__compiled_regexes["daily_time"].match(value):
            return value
        self.__logger.warning(f"Invalid JOBS_DAILY_TIME '{value}' (expected HH:MM, 24h), falling back to the default {self.__DEFAULT_DAILY_TIME}")
        return self.__DEFAULT_DAILY_TIME

    def __weekly_day(self) -> str:
        """Read JOBS_WEEKLY_DAY the same way (os.getenv); fall back on invalid/missing."""
        value = os.getenv("JOBS_WEEKLY_DAY", self.__DEFAULT_WEEKLY_DAY).strip().lower()
        if value in self.__WEEKLY_DAYS:
            return value
        self.__logger.warning(
            f"Invalid JOBS_WEEKLY_DAY '{value}' (expected one of {', '.join(self.__WEEKLY_DAYS)}), falling back to the default {self.__DEFAULT_WEEKLY_DAY}"
        )
        return self.__DEFAULT_WEEKLY_DAY

    def __str_to_schedule(self, every: str) -> schedule.Job:
        # day/week are anchored to an operator-chosen time-of-day (JOBS_DAILY_TIME/JOBS_WEEKLY_DAY)
        # instead of registration time: the schedule library otherwise anchors on whenever setup()
        # first runs, which drifts on every scheduler restart and can starve a job entirely if the
        # scheduler restarts more often than the job's cadence.
        if every == "day":
            return self._schedule.every().day.at(self.__daily_time())
        if every == "week":
            return getattr(self._schedule.every(), self.__weekly_day()).at(self.__daily_time())
        schedule_map = {
            "minute": self._schedule.every().minute,
            "hour": self._schedule.every().hour,
        }
        try:
            return schedule_map[every]
        except KeyError:
            raise ValueError(f"Can't convert string '{every}' to schedule")

    # ── Dispatch helpers ─────────────────────────────────────────────────

    def _forwarded_env(self) -> Dict[str, str]:
        """The scheduler settings a job reads in the worker (`job_env`), as this container holds them now.

        A value that cannot be forwarded is named once per distinct value, not on every dispatch (jobs are dispatched every minute).
        """
        seen = tuple((name, os.environ.get(name, "")) for name in FORWARDED_JOB_ENV)
        env = forwarded_job_env(os.environ, self.__logger if seen != self.__forwarded_seen else None)
        self.__forwarded_seen = seen
        return env

    def _build_dispatch_item(self, job: dict, plugin_id: str) -> dict:
        """Build a dispatch payload item from a validated job dict."""
        item = {
            "name": job["name"],
            "plugin_id": plugin_id,
            "file": job["file"],
            "path": job["path"],
            "every": job["every"],
            "reload": job.get("reload", False),
            "async": job.get("async", False),
            "regenerate": job.get("regenerate", False),
        }
        # DISABLE_CONFIGURATION_TESTING / IGNORE_FAIL_SENDING_CONFIG are documented for this container but read by jobs in the worker.
        if env := self._forwarded_env():
            item["env"] = env
        return item

    def dispatch_job(self, job: dict, plugin_id: str) -> Tuple[bool, list]:
        """Dispatch a single job to workers via the API."""
        return self.api_client.dispatch_jobs([self._build_dispatch_item(job, plugin_id)])

    def confirm_worker_liveness(self) -> bool:
        """Return whether the API's bounded Celery inspection found a live worker."""
        probe_error = None
        try:
            # expect_errors: a failed probe is diagnosed below, the client must not shout ERROR about it
            with self.api_client.expect_errors():
                if self.api_client._get("/jobs/queue", timeout=10).get("stats"):
                    return True
        except Exception as e:
            probe_error = e

        # [^/]* runs to the LAST @ before the path so a password containing @ is fully redacted
        broker_url = re_compile(r"://[^/]*@").sub("://***@", os.getenv("CELERY_BROKER_URL", "").strip() or "<not configured>")
        cause = f" (probe failed: {probe_error})" if probe_error is not None else ""
        self.__logger.warning(
            f"No Celery worker responded to the first-start dispatch through broker {broker_url}{cause}; jobs will remain queued until a worker connects. "
            "Start or repair the BunkerWeb worker."
        )
        return False

    def request_reload(self, test: bool = True) -> bool:
        """Request a reload of all BunkerWeb instances via the API."""
        self.__logger.info("Requesting nginx reload via API ...")
        success = self.api_client.reload_instances(test=test)
        if success:
            self.__logger.info("Successfully requested nginx reload")
        else:
            self.__logger.error("Error while requesting nginx reload")
        return success

    def try_api_readonly(self) -> Optional[bool]:
        """Is the database read-only? None when the API could not say, even after a short re-probe.

        An unknown answer is not "read-only": the callers below fail visibly on it instead of returning
        success without having dispatched anything.
        """
        return self.api_client.wait_readonly_state()

    # ── Schedule management ──────────────────────────────────────────────

    def setup(self):
        """Schedule periodic jobs (not 'once') for dispatch via the API."""
        for plugin, jobs in self.__jobs.items():
            for job in jobs:
                try:
                    every = job["every"]
                    if every != "once":
                        self.__str_to_schedule(every).do(self._dispatch_scheduled_job, job, plugin)
                except Exception as e:
                    self.__logger.error(f"Exception while scheduling job '{job['name']}' for plugin '{plugin}': {e}")

    @staticmethod
    def __retry_tag(job_name: str) -> str:
        return f"retry:{job_name}"

    def _dispatch_scheduled_job(self, job: dict, plugin_id: str, retries: int = 0):
        """Callback for schedule library — dispatches a single periodic job, or one of its ``retries``."""
        # This attempt supersedes a pending retry (it also removes the retry that is running now).
        tag = self.__retry_tag(job["name"])
        self._schedule.clear(tag)
        self.__logger.info(f"Dispatching scheduled job '{job['name']}' from plugin '{plugin_id}' ...")
        ok, runs = self.dispatch_job(job, plugin_id)
        if ok:
            return
        failed = f"Failed to dispatch scheduled job '{job['name']}' from plugin '{plugin_id}'"
        # A minute job's next run comes before any retry would.
        if job["every"] == "minute":
            self.__logger.error(failed)
        elif retries < len(self.__RETRY_MINUTES):
            delay = self.__RETRY_MINUTES[retries]
            self.__logger.warning(f"{failed}, retrying in {delay} minute(s)")
            self._schedule.every(delay).minutes.do(self._dispatch_scheduled_job, job, plugin_id, retries + 1).tag(tag)
        else:
            self.__logger.error(f"{failed} after {retries + 1} attempts, waiting for its next scheduled run")

    def run_pending(self) -> bool:
        """Run pending scheduled jobs (dispatches them to workers)."""
        pending_jobs = [job for job in self._schedule.jobs if job.should_run]

        if not pending_jobs:
            return True

        readonly = self.try_api_readonly()
        if readonly is None:
            # The jobs stay due, so the next tick asks again.
            self.__logger.warning("Cannot tell whether the database is read-only (API unreachable?), pending jobs will be dispatched on a later tick")
            return True
        if readonly:
            self.__logger.error("Database is in read-only mode, pending jobs will not be dispatched")
            return True

        try:
            for job in pending_jobs:
                # A periodic run earlier in this tick drops the retry of the same job.
                if job in self._schedule.jobs:
                    job.run()
            self.__logger.info("All pending scheduled jobs have been dispatched")
            return True
        except Exception as e:
            self.__logger.error(f"Exception while dispatching pending jobs: {e}")
            return False

    def run_once(self, plugins: Optional[List[str]] = None, ignore_plugins: Optional[List[str]] = None) -> bool:
        """Dispatch all 'once' jobs (optionally filtered by plugin). Returns True on success."""
        readonly = self.try_api_readonly()
        if readonly is None:
            self.__logger.error("Cannot tell whether the database is read-only (API unreachable?), jobs will not be dispatched")
            return False
        if readonly:
            self.__logger.error("Database is in read-only mode, jobs will not be dispatched")
            return True

        plugins = plugins or []
        dispatch_items = []

        for plugin, jobs in self.__jobs.items():
            if (plugins and plugin not in plugins) or (ignore_plugins and plugin in ignore_plugins):
                continue
            for job in jobs:
                dispatch_items.append(self._build_dispatch_item(job, plugin))

        if not dispatch_items:
            return True

        ok, runs = self.api_client.dispatch_jobs(dispatch_items)
        if not ok:
            self.__logger.error("Failed to dispatch once-jobs")
        return ok

    def run_single(self, job_name: str) -> bool:
        """Dispatch a single job by name. Returns True on success."""
        readonly = self.try_api_readonly()
        if readonly is None:
            self.__logger.error(f"Cannot tell whether the database is read-only (API unreachable?), single job '{job_name}' will not be dispatched")
            return False
        if readonly:
            self.__logger.error(f"Database is in read-only mode, single job '{job_name}' will not be dispatched")
            return True

        if self.__lock:
            self.__lock.acquire()

        try:
            for plugin, jobs in self.__jobs.items():
                for job in jobs:
                    if job["name"] == job_name:
                        ok, _ = self.dispatch_job(job, plugin)
                        if ok:
                            self._schedule.clear(self.__retry_tag(job_name))
                        return ok

            self.__logger.warning(f"Job '{job_name}' not found")
            return False
        finally:
            if self.__lock:
                self.__lock.release()

    def clear(self):
        self._schedule.clear()

    def reload(self, env: Dict[str, Any], *, changed_plugins: Optional[List[str]] = None, ignore_plugins: Optional[List[str]] = None) -> bool:
        """Reload the scheduler: update env, re-discover jobs, dispatch once-jobs, re-schedule periodic."""
        try:
            self.__set_env(env)
            self.clear()
            self.update_jobs()
            success = self.run_once(changed_plugins, ignore_plugins)
            self.setup()
            return success
        except Exception as e:
            self.__logger.error(f"Exception while reloading scheduler: {e}")
            return False

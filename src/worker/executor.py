import hashlib
import importlib.util
import sys
from pathlib import Path

from instance_state import row_kind  # type: ignore # (/usr/share/bunkerweb/utils is on PYTHONPATH in every worker target)
from Database import close_created_databases  # type: ignore # (/usr/share/bunkerweb/db is on PYTHONPATH in every worker target)

ALLOWED_ROOTS = (
    Path("/usr/share/bunkerweb/core"),
    Path("/etc/bunkerweb/plugins"),
    Path("/etc/bunkerweb/pro/plugins"),
)


class JobExecutor:
    """Execute a dynamic BunkerWeb job module in-process."""

    def __init__(self, logger):
        self.logger = logger
        # Why the last run() returned a failure code, as TEXT A RUN ROW MAY CARRY: a fixed sentence or, for an exception, its type and errno name (`row_kind`), never an
        # absolute path or the message of an exception. run() is the only place that sees the failure -- it returns a bare int -- so without this the caller can persist nothing
        # more than "2". The full message (path, exception text) goes to the worker log only.
        self.last_error = None

    def run(self, job_data: dict) -> int:
        self.last_error = None
        name = job_data["name"]
        job_file = Path(job_data["file"])
        jobs_path = Path(job_data["path"]).resolve().joinpath("jobs")
        resolved = jobs_path.joinpath(job_file).resolve()

        if job_file.is_absolute() or ".." in job_file.parts or not resolved.is_relative_to(jobs_path):
            return self._fail(
                f"Job file '{job_data['file']}' must stay within the plugin jobs directory {jobs_path}", "Job file must stay within the plugin jobs directory"
            )

        if not self._is_allowed_job_path(resolved):
            return self._fail(f"Path {resolved} is outside allowed job directories", "Job file is outside allowed job directories")

        if not resolved.is_file():
            return self._fail(f"Job file not found: {resolved}", "Job file not found")

        self.logger.info(f"Executing job '{name}' from {resolved}")

        inserted_paths: list[str] = []
        for import_path in (resolved.parent.as_posix(), resolved.parent.parent.as_posix()):
            if import_path not in sys.path:
                sys.path.insert(0, import_path)
                inserted_paths.append(import_path)

        try:
            module_name = f"bw_job_{name}_{hashlib.md5(resolved.as_posix().encode('utf-8')).hexdigest()[:8]}"
            spec = importlib.util.spec_from_file_location(module_name, resolved.as_posix())
            if spec is None or spec.loader is None:
                return self._fail(f"Cannot create module spec for {resolved}", "Job module could not be loaded")

            module = importlib.util.module_from_spec(spec)
            # The job's own Database objects are closed here, not left to the GC (see close_created_databases). The scope never
            # replaces what leaves the job: a `sys.exit` code and an exception reach the caller as the job raised them.
            with close_created_databases():
                spec.loader.exec_module(module)
            return 0
        except Exception as exc:
            return self._fail(f"Job '{name}' failed: {exc}", f"Job '{name}' failed: {row_kind(exc)}", exc_info=True)
        finally:
            for import_path in reversed(inserted_paths):
                if import_path in sys.path:
                    sys.path.remove(import_path)

    def _fail(self, message: str, row: str, *, exc_info: bool = False) -> int:
        """Log the failure and keep `row` (the same failure without a path or an exception message), so the caller can record it against the job run."""
        self.logger.error(message, exc_info=exc_info)
        self.last_error = row
        return 2

    def _is_allowed_job_path(self, resolved: Path) -> bool:
        for root in ALLOWED_ROOTS:
            try:
                resolved.relative_to(root.resolve())
                return True
            except ValueError:
                continue
        return False

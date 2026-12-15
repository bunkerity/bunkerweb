import subprocess
from os import sep
from pathlib import Path
from typing import List

ERROR_LOG_FILE = Path(sep, "var", "log", "bunkerweb", "error.log")
SCHEDULER_LOG_FILE = Path(sep, "var", "log", "bunkerweb", "scheduler.log")
LINUX_CONTAINER = "bunkerweb-linux"

# `log_from` values with a log file on the Linux arm. The scheduler writes `scheduler.log` (LOG_TYPES=file, see
# src/linux/scripts/bunkerweb-scheduler.sh). The database runs in its own `bw-db` container, the broker and the worker
# only log to the journal, and there is no autoconf: none of those has a file here.
LINUX_LOG_FILES = {"bunkerweb": ERROR_LOG_FILE, "scheduler": SCHEDULER_LOG_FILE}


def read_log_file(path: Path, *, is_freebsd: bool) -> List[str]:
    """Return the lines of a log file of the Linux arm.

    The package ships the files mode 0640 owned by `nginx`, so the runner user cannot open them: read them as root inside
    the container, the way `tests/scripts/wait.sh` does. FreeBSD has no container and the harness owns the files there.
    """
    if is_freebsd:
        with path.open("r", encoding="utf-8") as file:
            return file.readlines()

    result = subprocess.run(["docker", "exec", "-u", "0", LINUX_CONTAINER, "cat", path.as_posix()], capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise RuntimeError(f"Could not read {path} in {LINUX_CONTAINER}: {(result.stderr or result.stdout).strip()}")
    return result.stdout.splitlines(keepends=True)


def read_error_log(*, is_freebsd: bool) -> List[str]:
    return read_log_file(ERROR_LOG_FILE, is_freebsd=is_freebsd)

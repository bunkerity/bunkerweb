"""File and syslog log destinations never receive ANSI escape sequences; stderr keeps them."""

import logging
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
UTILS = ROOT / "src" / "common" / "utils"

SCRIPT = """
import sys
sys.path.insert(0, {utils!r})
from logger import getLogger
getLogger("T").warning("\\033[1;91mred\\033[0m box")
"""


def test_strip_ansi_formatter_cleans_records():
    sys.path.insert(0, str(UTILS))
    try:
        from logger import StripAnsiFormatter
    finally:
        sys.path.remove(str(UTILS))

    record = logging.LogRecord("UPDATE-CHECK", logging.WARNING, "", 0, "\033[1;91m+———+\033[0m\n\033[1;92mVersion 1.6.17\033[0m", (), None)
    formatted = StripAnsiFormatter("%(message)s").format(record)
    assert formatted == "+———+\nVersion 1.6.17"


def test_file_handler_is_clean_and_stderr_keeps_colours(tmp_path):
    log_file = tmp_path / "scheduler.log"
    env = {"LOG_TYPES": "stderr file", "LOG_FILE_PATH": str(log_file), "PATH": "/usr/bin:/bin"}
    result = subprocess.run([sys.executable, "-I", "-c", SCRIPT.format(utils=str(UTILS))], env=env, capture_output=True, text=True, check=True)
    assert "\x1b[1;91m" in result.stderr
    written = log_file.read_text()
    assert "red box" in written
    assert "\x1b" not in written

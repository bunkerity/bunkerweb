"""1.6.20~rc1 installer fixes (W3-INST): BW-2935, BW-2791 and S17 of BW-2779.

Every test lifts the real function out of the joined installer and runs it in bash with stubbed collaborators:
no daemon, no host mutation, no sudo. BW_TEST_INSTALLER_DIR points the suite at another copy of misc/installer
(the red run against an unfixed tree).
"""

import os
import re
import subprocess
from pathlib import Path

import pytest
from _t7_helpers import BASH, ROOT

PARTS = Path(os.environ.get("BW_TEST_INSTALLER_DIR") or ROOT / "misc" / "installer")


@pytest.fixture(scope="module")
def text(tmp_path_factory):
    joined = tmp_path_factory.mktemp("rc1620") / "joined.sh"
    subprocess.run(["sh", str(PARTS / "build.sh"), str(joined)], check=True, timeout=60)
    return joined.read_text(encoding="utf-8")


def fn(text, name):
    match = re.search(rf"^{re.escape(name)}\(\) \{{\n.*?^\}}\n", text, re.M | re.S)
    assert match, f"{name}() not found in the installer"
    return match.group(0)


def _login_helper(text):
    """The login probe the fix adds; absent from an unfixed tree, which is what the red run measures."""
    return fn(text, "_local_db_login_ok") if "_local_db_login_ok() {" in text else ""


def bash(script, env=None):
    return subprocess.run(
        [BASH, "-c", script], capture_output=True, text=True, check=False, timeout=60, env={"PATH": "/usr/bin:/bin", "NO_COLOR": "1", **(env or {})}
    )


# --------------------------------------------------------------------------- .env values Compose would cut


@pytest.mark.parametrize(
    "value",
    (
        "Abc #def1!",  # Compose starts a comment at " #": the password would end at "Abc"
        "Abc\t#def1!",
        " Leading1!",  # an unquoted value is trimmed
        "Trailing1! ",
        "has\rcr1A!",
    ),
)
def test_a_value_compose_would_cut_or_trim_is_refused(text, value):
    out = subprocess.run(
        [BASH, "-c", f'{fn(text, "validate_docker_env_value")}\nvalidate_docker_env_value "$1"', "_", value], capture_output=True, text=True, check=False
    )
    assert out.returncode == 1, repr(value)


@pytest.mark.parametrize("value", ("Abc#def1!x", "inner space1A!", "p@ss:w0rd/Aa1", "http://u:p@10.0.0.1:8888"))
def test_a_value_compose_keeps_whole_is_accepted(text, value):
    out = subprocess.run(
        [BASH, "-c", f'{fn(text, "validate_docker_env_value")}\nvalidate_docker_env_value "$1"', "_", value], capture_output=True, text=True, check=False
    )
    assert out.returncode == 0, repr(value)

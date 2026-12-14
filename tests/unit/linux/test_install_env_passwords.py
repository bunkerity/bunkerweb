"""A password given through BW_* gets the same validation as its CLI flag (dev 96738a278)."""

import os
import subprocess

import pytest
from _installer_single import SCRIPT


def _run_dry(*args, env=None):
    return subprocess.run(
        ["bash", str(SCRIPT), "--dry-run", "--yes", "--no-tui", *args, "--full"],
        capture_output=True,
        text=True,
        env=os.environ | {"NO_COLOR": "1"} | (env or {}),
    )


@pytest.mark.parametrize(
    ("variable", "flag", "password", "valid_password", "message"),
    [
        ("BW_DB_PASSWORD", "--db-password", "short", "Valid-db-12", "8+ chars, no quotes/backslashes"),
        ("BW_UI_ADMIN_PASSWORD", "--ui-admin-password", "nocapitals123!", "Valid-ui-12!", "one lowercase, one uppercase, one digit, one special"),
        ("BW_DB_PASSWORD", "--db-password", "Valid-db-1\nsecond-line", "Valid-db-12", "8+ chars, no quotes/backslashes"),
        ("BW_DB_PASSWORD", "--db-password", "Valid-db-1\rsecond-line", "Valid-db-12", "8+ chars, no quotes/backslashes"),
        ("BW_UI_ADMIN_PASSWORD", "--ui-admin-password", "Valid-ui-1!\nsecond-line", "Valid-ui-12!", "one lowercase, one uppercase, one digit, one special"),
        ("BW_UI_ADMIN_PASSWORD", "--ui-admin-password", "Valid-ui-1!\rsecond-line", "Valid-ui-12!", "one lowercase, one uppercase, one digit, one special"),
        ("BW_REDIS_PASSWORD", "--redis-password", "redis\nsecond-line", "ok", "must be a single line"),
        ("BW_REDIS_PASSWORD", "--redis-password", "redis\rsecond-line", r"a\b", "must be a single line"),
    ],
)
def test_password_validation_matches_for_environment_and_flags(variable, flag, password, valid_password, message):
    from_environment = _run_dry(env={variable: password})
    from_flag = _run_dry(flag, password)
    for result in (from_environment, from_flag):
        output = result.stdout + result.stderr
        assert result.returncode == 1, output
        assert message in output
        assert password not in output

    # A valid flag overrides an invalid environment value, and a valid env value works on its own.
    assert _run_dry(flag, valid_password, env={variable: password}).returncode == 0
    assert _run_dry(env={variable: valid_password}).returncode == 0

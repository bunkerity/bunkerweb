"""A failed coverage part must survive the other parts finishing successfully."""

import os
import subprocess
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[3]


@pytest.mark.parametrize("failure", ["", "sqlite-db", "sqlite-scheduler", "sqlite-rest"])
def test_coverage_step_waits_for_every_part(tmp_path, failure):
    workflow = yaml.safe_load((ROOT / ".github/workflows/unit-tests.yml").read_text())
    steps = workflow["jobs"]["coverage"]["steps"]
    script = next(step["run"] for step in steps if step["name"] == "Measure unit tests (SQLite and legacy subprocesses)")
    (tmp_path / ".cache/unit-coverage").mkdir(parents=True)
    timeout = tmp_path / "timeout"
    timeout.write_text('#!/bin/sh\necho "measured $COVERAGE_FILE"\n[ "${COVERAGE_FILE##*/}" != "$FAIL_PART" ]\n')
    timeout.chmod(0o755)
    result = subprocess.run(
        ["bash", "-eo", "pipefail", "-c", script],
        cwd=tmp_path,
        env=os.environ | {"PATH": f"{tmp_path}:{os.environ['PATH']}", "FAIL_PART": failure},
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert (result.returncode != 0) == bool(failure), result.stdout + result.stderr
    for part in ("db", "scheduler", "rest"):
        assert f"measured .cache/unit-coverage/sqlite-{part}" in result.stdout

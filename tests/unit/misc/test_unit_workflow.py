"""Keep optional local dependencies mandatory in the corresponding CI jobs."""

from pathlib import Path

import pytest
import yaml

WORKFLOW = yaml.safe_load((Path(__file__).resolve().parents[3] / ".github/workflows/unit-tests.yml").read_text())
assert isinstance(WORKFLOW, dict)
JOBS = WORKFLOW["jobs"]


@pytest.mark.parametrize("job", ["sqlite", "matrix"])
def test_domino_installed_before_pytest(job):
    steps = JOBS[job]["steps"]
    before_tests = steps[: next(i for i, step in enumerate(steps) if step.get("run", "").startswith("pytest "))]
    assert any(step.get("working-directory") == "tests/unit/ui" and "npm ci --ignore-scripts" in step["run"] for step in before_tests)


def test_mysql_matrix():
    job = JOBS["mysql"]
    assert job["if"] == JOBS["matrix"]["if"]
    assert set(job["strategy"]["matrix"]["version"]) == {"8.4", "9"}
    assert job["services"]["mysql"]["image"] == "mysql:${{ matrix.version }}"
    run = next(step for step in job["steps"] if "--db-engines=mysql" in step.get("run", ""))
    assert run["env"]["BW_TEST_MYSQL_URI"].startswith("mysql://")
    assert "tests/unit/db tests/unit/backup" in run["run"]

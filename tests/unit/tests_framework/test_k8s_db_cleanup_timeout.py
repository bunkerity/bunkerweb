"""The Kubernetes cleanup must bound its database `kubectl delete` and name what it was waiting on when that delete fails.

CI run 49509506250 (K8s `backup` and `db`) passed its test and then sat in `kubectl delete -f tests/misc/k8s/mysql.yml` until
the 115 min job cap: with no `--timeout` kubectl waits a week for the namespace to terminate, and nothing was left to read.
"""

import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
UTILS = ROOT / "tests/scripts/utils.sh"
WORKFLOW = ROOT / ".github/workflows/integration-tests.yml"

# cleanup_stack removes /tmp/services.yml and reads /tmp/example_stack.txt: never run it over a real run's files.
pytestmark = pytest.mark.skipif(
    any(Path(p).exists() for p in ("/tmp/services.yml", "/tmp/example_stack.txt")), reason="a harness run owns /tmp/services.yml or /tmp/example_stack.txt"
)

# `delete` fails for a manifest named in $FAIL_DELETE, and for one named in $ABSENT unless `--ignore-not-found` is passed (as the real
# kubectl does for a resource that does not exist); the database pod list is the only non-empty answer.
FAKE_KUBECTL = """#!/bin/sh
echo "$@" >> "$KUBECTL_LOG"
case "$*" in
    "get pods -n bunkerweb-db"*) echo "bunkerweb-db-6d9f7c" ;;
esac
if [ "$1" = delete ] && [ -n "$FAIL_DELETE" ]; then
    case "$*" in *"$FAIL_DELETE"*) echo "error: timed out waiting for the condition on namespaces/bunkerweb-db" >&2; exit 1 ;; esac
fi
if [ "$1" = delete ] && [ -n "$ABSENT" ]; then
    for name in $ABSENT; do
        case "$*" in *"$name"*) case "$*" in *--ignore-not-found*) ;; *) echo "Error from server (NotFound): namespaces \\"bunkerweb-db\\" not found" >&2; exit 1 ;; esac ;; esac
    done
fi
exit 0
"""
FAKE_REDIS_CLI = '#!/bin/sh\n[ "$3" = get ] && [ "$4" = database ] && echo "$FAKE_DATABASE"\n[ "$3" = get ] && [ "$4" = need_socket ] && echo 0\nexit 0\n'


def _cleanup(tmp_path, database, fail_delete="", absent=""):
    """Run cleanup_stack for the Kubernetes arm with a fake kubectl and redis-cli; returns (result, recorded kubectl calls)."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name, body in (("kubectl", FAKE_KUBECTL), ("redis-cli", FAKE_REDIS_CLI)):
        (bin_dir / name).write_text(body, encoding="utf-8")
        (bin_dir / name).chmod(0o755)
    env = {
        **os.environ,
        "PATH": f"{bin_dir}:{os.environ['PATH']}",
        "KUBECTL_LOG": str(tmp_path / "kubectl.log"),
        "FAKE_DATABASE": database,
        "FAIL_DELETE": fail_delete,
        "ABSENT": absent,
        "TESTS_REDIS_PORT": "1",
    }
    # Run from tmp_path: the function removes ./geckodriver.log and the fake kubectl never reads the manifests it is given.
    result = subprocess.run(
        ["bash", "-c", f"source {UTILS}; cleanup_stack 0", "test", "kubernetes", "core"], cwd=tmp_path, env=env, capture_output=True, text=True, timeout=60
    )
    log = tmp_path / "kubectl.log"
    return result, log.read_text(encoding="utf-8").splitlines() if log.exists() else []


def _db_deletes(calls):
    return [
        call
        for call in calls
        if call.startswith("delete ") and any(f"tests/misc/k8s/{name}.yml" in call for name in ("mariadb", "mysql", "postgresql", "oracle"))
    ]


@pytest.mark.parametrize("database", ["mysql", "mariadb", "postgresql", "error"])
def test_every_database_delete_is_bounded(tmp_path, database):
    result, calls = _cleanup(tmp_path, database)
    assert result.returncode == 0, result.stdout + result.stderr
    deletes = _db_deletes(calls)
    assert len(deletes) == (4 if database == "error" else 1), calls
    assert all("--timeout=180s" in call for call in deletes), deletes


def test_failed_delete_dumps_state_and_fails_the_cleanup(tmp_path):
    result, calls = _cleanup(tmp_path, "mysql", fail_delete="mysql.yml")
    assert result.returncode == 1, result.stdout + result.stderr
    assert "Failed to delete mysql" in result.stdout
    assert "State of namespace bunkerweb-db" in result.stdout
    assert any(call.startswith("get namespace bunkerweb-db") for call in calls), calls
    assert any(call.startswith("get all,pvc -n bunkerweb-db") for call in calls), calls
    # The dump is diagnostics, not a second cleanup: nothing after the failed delete is deleted.
    assert calls.index(next(c for c in calls if c.startswith("get namespace bunkerweb-db"))) > calls.index(next(c for c in calls if "mysql.yml" in c))


def test_fallback_failed_delete_dumps_state_and_fails_the_cleanup_after_trying_all_four(tmp_path):
    # `database` is "error" when the Redis lookup of the database failed: the four manifests are deleted in a row.
    result, calls = _cleanup(tmp_path, "error", fail_delete="mysql.yml")
    assert result.returncode == 1, result.stdout + result.stderr
    assert "State of namespace bunkerweb-db" in result.stdout
    assert any(call.startswith("get namespace bunkerweb-db") for call in calls), calls
    # The failure comes after the loop, so a failed mysql delete does not skip the manifests behind it (the EXIT trap runs the cleanup a second time).
    first_pass = _db_deletes(calls)[:4]
    assert [name for name in ("mariadb", "mysql", "postgresql", "oracle") for call in first_pass if f"/{name}.yml" in call] == [
        "mariadb",
        "mysql",
        "postgresql",
        "oracle",
    ]


def test_fallback_tolerates_manifests_that_do_not_exist(tmp_path):
    # Three of the four are normally absent: that alone is no failure and no dump.
    result, calls = _cleanup(tmp_path, "error", absent="mariadb.yml postgresql.yml oracle.yml")
    assert result.returncode == 0, result.stdout + result.stderr
    assert len(_db_deletes(calls)) >= 4, calls
    assert "State of namespace" not in result.stdout


def test_successful_delete_does_not_dump(tmp_path):
    result, calls = _cleanup(tmp_path, "mysql")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "State of namespace" not in result.stdout
    assert not any(call.startswith(("get namespace", "get all,pvc", "get events")) for call in calls), calls


def test_workflow_bounds_the_test_step_and_dumps_state_after_it():
    workflow = WORKFLOW.read_text(encoding="utf-8")
    step = workflow.index("      - name: Run test\n")
    nxt = workflow.index("      - name:", step + 1)
    # Kubernetes only: every other integration keeps the 115 min job cap it had before the bound existed.
    assert "timeout-minutes: ${{ needs.setup.outputs.integration == 'Kubernetes' && 105 || 115 }}" in workflow[step:nxt]
    assert "\n    timeout-minutes: 115\n" in workflow
    assert "name: Kubernetes state after a failed test run" in workflow[nxt : nxt + 200]
    assert "if: failure() && needs.setup.outputs.integration == 'Kubernetes'" in workflow[nxt : nxt + 400]

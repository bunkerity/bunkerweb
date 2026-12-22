"""A scheduler polling across an API restart can leave spurious errors in the next action's logs."""

from pathlib import Path

UTILS = Path(__file__).resolve().parents[3] / "tests/scripts/utils.sh"
RESTART = UTILS.read_text().split("function restart_stack () {", 1)[1].split("\n}", 1)[0]


def test_linux_stops_scheduler_before_truncation_and_starts_it_after_workers():
    linux = RESTART.split("if $IS_FREEBSD ; then", 1)[1].split("\n        else\n", 1)[1]
    stop = linux.index("systemctl stop bunkerweb-scheduler")
    assert stop < linux.index("truncate -s 0 /var/log/bunkerweb/scheduler.log")
    assert "systemctl stop bunkerweb " not in linux
    assert "systemctl stop bunkerweb\n" not in linux
    units = linux.index("for unit in bunkerweb-api bunkerweb-worker bunkerweb-worker-heavy")
    assert linux.rindex("truncate -s 0") < units
    assert units < linux.index('systemctl restart "$unit"') < linux.index("systemctl start bunkerweb-scheduler")


def test_compose_keeps_scheduler_down_through_api_and_worker_restart():
    down = RESTART.index("docker-compose.scheduler.yml down")
    up = RESTART.index("docker-compose.scheduler.yml up -d")
    assert down < RESTART.index("for _component in api worker") < RESTART.index('docker-compose.${_component}.yml" up -d') < up


def test_kubernetes_restarts_scheduler_and_api_with_rollouts():
    assert "kubectl rollout restart -n bunkerweb deployment bunkerweb-scheduler" in RESTART
    assert "kubectl rollout restart -n bunkerweb deployment bunkerweb-api" in RESTART

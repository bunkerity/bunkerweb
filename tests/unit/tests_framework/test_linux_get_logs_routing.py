"""On the Linux arm `get_logs(..., log_from=X)` must read component X's log, never `error.log` for all of them.

Before, the Linux branch ignored `log_from`, so `not_log: "❌"` with `log_from: "scheduler"` (tests/core/db.yml, upgrade.yml,
healthcheck.yml, ...) inspected NGINX's error log and passed whatever the scheduler had logged.

`tests/utils/__init__.py` imports docker, kubernetes and dotenv, none of which the unit venv has: load it as a package with
those three stubbed, so the real `get_logs` runs.
"""

import importlib.util
import logging
import subprocess
import sys
import types
from pathlib import Path

import pytest

UTILS_DIR = Path(__file__).resolve().parents[3] / "tests/utils"
PACKAGE = "bw_tests_utils"

ERROR_LOG = "/var/log/bunkerweb/error.log"
SCHEDULER_LOG = "/var/log/bunkerweb/scheduler.log"
CONTENTS = {
    ERROR_LOG: "nginx notice: BunkerWeb is ready to fool you\n",
    SCHEDULER_LOG: "SCHEDULER - ❌ Something broke in the scheduler\n",
}


@pytest.fixture
def utils(monkeypatch):
    docker_calls = []
    stubs = {
        "dotenv": types.SimpleNamespace(dotenv_values=lambda *a, **k: {}),
        f"{PACKAGE}.docker": types.SimpleNamespace(
            get_logs=lambda logger, _type, since: docker_calls.append(_type) or [f"docker logs of {_type}\n"],
            run_command=lambda *a, **k: (0, ""),
        ),
        f"{PACKAGE}.k8s": types.SimpleNamespace(get_logs=lambda *a, **k: [], run_command=lambda *a, **k: ""),
    }
    for name, module in stubs.items():
        monkeypatch.setitem(sys.modules, name, module)

    spec = importlib.util.spec_from_file_location(PACKAGE, UTILS_DIR / "__init__.py", submodule_search_locations=[str(UTILS_DIR)])
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    monkeypatch.setitem(sys.modules, PACKAGE, module)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "IS_FREEBSD", False)
    setattr(module, "docker_calls", docker_calls)
    return module


@pytest.fixture
def fake_container(monkeypatch):
    """`docker exec -u 0 bunkerweb-linux cat <path>` answers with distinct contents per path."""
    reads = []

    def fake_run(command, **kwargs):
        reads.append(command[-1])
        content = CONTENTS.get(command[-1])
        if content is None:
            return subprocess.CompletedProcess(command, 1, stdout="", stderr="No such file")
        return subprocess.CompletedProcess(command, 0, stdout=content, stderr="")

    monkeypatch.setattr(subprocess, "run", fake_run)
    return reads


LOGGER = logging.getLogger("test")


def test_scheduler_reads_the_scheduler_log_not_error_log(utils, fake_container):
    assert utils.get_logs(LOGGER, "Linux", log_from="scheduler") == [CONTENTS[SCHEDULER_LOG]]
    assert fake_container == [SCHEDULER_LOG]


def test_bunkerweb_and_the_default_read_error_log(utils, fake_container):
    assert utils.get_logs(LOGGER, "Linux", log_from="bunkerweb") == [CONTENTS[ERROR_LOG]]
    assert utils.get_logs(LOGGER, "Linux") == [CONTENTS[ERROR_LOG]]


def test_db_yml_negative_assertion_sees_a_scheduler_failure(utils, fake_container):
    """tests/core/db.yml:31 — `not_log: "❌"`, `log_from: "scheduler"`: the error log is clean, the scheduler's is not."""
    lines = utils.get_logs(LOGGER, "Linux", log_from="scheduler")
    assert any("❌" in line for line in lines), "the check would pass although the scheduler logged a failure"


def test_database_reads_the_database_container(utils, fake_container):
    assert utils.get_logs(LOGGER, "Linux", log_from="database") == ["docker logs of database\n"]
    assert utils.docker_calls == ["database"]
    assert fake_container == []


@pytest.mark.parametrize("log_from", ["broker", "controller"])
def test_a_component_without_a_linux_log_is_refused(utils, fake_container, log_from):
    with pytest.raises(ValueError, match=log_from):
        utils.get_logs(LOGGER, "Linux", log_from=log_from)
    assert fake_container == []
    assert utils.docker_calls == []


def test_freebsd_routes_the_same_way_with_direct_reads(utils, monkeypatch, tmp_path):
    error, scheduler = tmp_path / "error.log", tmp_path / "scheduler.log"
    error.write_text("e\n", encoding="utf-8")
    scheduler.write_text("s\n", encoding="utf-8")
    monkeypatch.setattr(utils, "IS_FREEBSD", True)
    monkeypatch.setitem(utils.LINUX_LOG_FILES, "bunkerweb", error)
    monkeypatch.setitem(utils.LINUX_LOG_FILES, "scheduler", scheduler)
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: pytest.fail("FreeBSD must not shell out"))

    assert utils.get_logs(LOGGER, "Linux", log_from="scheduler") == ["s\n"]
    assert utils.get_logs(LOGGER, "Linux", log_from="bunkerweb") == ["e\n"]


def test_core_runner_hands_log_from_to_get_logs():
    """tests/core.py runs on import, so check the wiring in source: both `log` and `not_log` must pass the spec's `log_from`."""
    source = (UTILS_DIR.parent / "core.py").read_text(encoding="utf-8")
    assert source.count("get_logs(LOGGER, ARGS.integration, log_from=log_from)") == 2

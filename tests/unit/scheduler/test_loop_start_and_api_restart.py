"""The polling loop and the reload block of ``main.py``: a signal during start-up, an API that restarts, two changes in one tick.

The loop lives under ``__main__`` and never ends, so the part from the error budget to the end of the outer
loop's body is cut out of the syntax tree and run once against fakes.
"""

import ast
import importlib.util
import sys
from pathlib import Path
from threading import Event
from unittest.mock import patch

import pytest

_MAIN_PATH = Path(__file__).resolve().parents[3] / "src" / "scheduler" / "main.py"
_REAL_MKDIR = Path.mkdir


@pytest.fixture(scope="module")
def scheduler_main(tmp_path_factory):
    sandbox = tmp_path_factory.mktemp("loop-sandbox")

    def _mkdir(self, *args, **kwargs):
        target = self if self.is_relative_to(sandbox) or not self.is_absolute() else sandbox.joinpath(*self.parts[1:])
        return _REAL_MKDIR(target, *args, **kwargs)

    spec = importlib.util.spec_from_file_location("bw_scheduler_main_loop", _MAIN_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules["bw_scheduler_main_loop"] = module
    with patch.object(Path, "mkdir", _mkdir):
        spec.loader.exec_module(module)
    yield module
    sys.modules.pop("bw_scheduler_main_loop", None)


def _loop_source() -> str:
    for node in ast.walk(ast.parse(_MAIN_PATH.read_text(encoding="utf-8"))):
        if isinstance(node, ast.While) and ast.unparse(node.test) == "True":
            starts = [i for i, stmt in enumerate(node.body) if ast.unparse(stmt) == "errors = 0"]
            if starts:
                return ast.unparse(ast.Module(body=node.body[starts[-1] :], type_ignores=[]))
    raise AssertionError("the polling loop was not found in main.py")


IDLE = {
    "pro_plugins_changed": False,
    "last_pro_plugins_change": None,
    "external_plugins_changed": False,
    "last_external_plugins_change": None,
    "custom_configs_changed": False,
    "last_custom_configs_change": None,
    "plugins_config_changed": {},
    "instances_changed": False,
    "last_instances_change": None,
}


class _Stopped(Exception):
    pass


class _Api:
    readonly = False

    def __init__(self, metadata, failures=None, config=None):
        self.metadata = metadata
        self.failures = dict(failures or {})  # method name -> how many calls answer 503
        self.config = config or {}
        self.endpoint_updates = []

    def _answer(self, name, value):
        if self.failures.get(name, 0) > 0:
            self.failures[name] -= 1
            raise RuntimeError(f"503 from the API on {name}")
        return value

    def get_metadata(self):
        return self.metadata

    def get_custom_configs(self):
        return self._answer("get_custom_configs", ["a config"])

    def get_config(self):
        return self._answer("get_config", dict(self.config))

    def get_instances(self):
        return self._answer("get_instances", [{"hostname": "bw"}])

    def update_instance_endpoints(self, instances, port, server_name):
        self.endpoint_updates.append((port, server_name))
        return ""


class _Scheduler:
    def run_pending(self):
        pass

    def run_single(self, name):
        return True

    def update_jobs(self):
        pass


class _Logger:
    def __getattr__(self, name):
        return lambda *args, **kwargs: None


def _run(scheduler_main, tmp_path, api, **overrides):
    """One pass of the loop: it returns once the change it saw has been rebuilt on disk."""
    written = []

    def _stop(status):
        raise _Stopped(status)

    namespace = (
        dict(vars(scheduler_main))
        | {
            "API_CLIENT": api,
            "SCHEDULER": _Scheduler(),
            "LOGGER": _Logger(),
            "APPLYING_CHANGES": Event(),
            "DB_LOCK_FILE": tmp_path / "db.lock",
            "RUN": True,
            "FIRST_START": False,
            "NEED_RELOAD": False,
            "RUN_JOBS_ONCE": False,
            "CONFIG_NEED_GENERATION": False,
            "CONFIGS_NEED_GENERATION": False,
            "PLUGINS_NEED_GENERATION": False,
            "PRO_PLUGINS_NEED_GENERATION": False,
            "CERTIFICATES_NEED_DEPLOYMENT": False,
            "changed_plugins": [],
            "old_changes": {},
            "last_dispatch": None,
            "env": {},
            "sleep": lambda seconds: None,
            "run_pending": lambda: None,
            "collect": lambda: None,
            "stop": _stop,
            "rescan_configs_on_reload": lambda: False,
            "generate_custom_configs": lambda configs: written.append(configs),
            "generate_external_plugins": lambda *args: written.append("plugins"),
        }
        | overrides
    )
    source = "for _pass in (0,):\n" + "\n".join("    " + line for line in _loop_source().splitlines())
    exec(compile(source, str(_MAIN_PATH), "exec"), namespace)
    namespace["written"] = written
    return namespace


def test_a_sighup_during_start_up_reaches_the_rebuild(scheduler_main, tmp_path):
    rescans = iter([True])

    result = _run(scheduler_main, tmp_path, _Api(IDLE), rescan_configs_on_reload=lambda: next(rescans, False))

    assert result["written"] == [["a config"]]


@pytest.mark.parametrize("failing", ["get_custom_configs", "get_config"])
def test_a_503_while_a_change_is_read_is_retried(scheduler_main, tmp_path, failing):
    changed = IDLE | {"custom_configs_changed": True, "last_custom_configs_change": "t1"}

    result = _run(scheduler_main, tmp_path, _Api(changed, {failing: 2}))

    assert result["written"][-1] == ["a config"]
    assert result["NEED_RELOAD"] and result["CONFIG_NEED_GENERATION"], "the change must still be dispatched"


def test_an_endpoint_change_survives_a_503_on_the_instance_list(scheduler_main, tmp_path):
    changed = IDLE | {"custom_configs_changed": True, "last_custom_configs_change": "t1"}
    api = _Api(changed, {"get_instances": 1}, config={"API_HTTP_PORT": "6000"})

    result = _run(scheduler_main, tmp_path, api)

    assert api.endpoint_updates == [(6000, "bwapi")]
    assert result["env"]["API_HTTP_PORT"] == "6000"


def test_an_api_that_stays_down_still_stops_the_scheduler(scheduler_main, tmp_path):
    changed = IDLE | {"custom_configs_changed": True, "last_custom_configs_change": "t1"}

    with pytest.raises(_Stopped):
        _run(scheduler_main, tmp_path, _Api(changed, {"get_custom_configs": 100}))


@pytest.mark.parametrize("kind", ["external", "pro"])
def test_a_plugin_installed_with_a_setting_change_runs_every_once_job(scheduler_main, tmp_path, kind):
    changed = IDLE | {f"{kind}_plugins_changed": True, f"last_{kind}_plugins_change": "t1", "plugins_config_changed": {"gzip": "t1"}}

    result = _run(scheduler_main, tmp_path, _Api(changed))

    assert result["RUN_JOBS_ONCE"] and not result["changed_plugins"], "the filter leaves out the new plugin's once jobs"


def test_a_setting_change_alone_keeps_the_filter(scheduler_main, tmp_path):
    result = _run(scheduler_main, tmp_path, _Api(IDLE | {"plugins_config_changed": {"gzip": "t1"}}))

    assert result["changed_plugins"] == ["gzip"]


class _StartApi(_Api):
    """The first pass: ``certificates_changed`` as the jobs of that pass leave it."""

    def __init__(self, before, after, readonly=False):
        super().__init__(IDLE | before)
        self.after = IDLE | after
        self.readonly = readonly

    def checked_changes(self, changes, value=True):
        return ""


class _StartScheduler(_Scheduler):
    def __init__(self, api):
        self.api = api
        self.passes = 0
        self.dispatched = []

    def reload(self, env, **kwargs):
        self.passes += 1
        if not self.api.readonly:
            self.api.metadata = self.api.after
        return True

    def confirm_worker_liveness(self):
        return True

    def run_single(self, name):
        self.dispatched.append(name)
        return True


def _start(scheduler_main, tmp_path, api):
    """The outer loop from the first pass, until the poll loop has slept a few times."""
    node = next(n for n in ast.walk(ast.parse(_MAIN_PATH.read_text(encoding="utf-8"))) if isinstance(n, ast.While) and ast.unparse(n.test) == "True")
    scheduler = _StartScheduler(api)
    ticks = []
    noted = []

    def _sleep(seconds):
        ticks.append(seconds)
        if len(ticks) >= 5:
            raise _Stopped("enough polls")

    namespace = dict(vars(scheduler_main)) | {
        "API_CLIENT": api,
        "SCHEDULER": scheduler,
        "LOGGER": _Logger(),
        "APPLYING_CHANGES": Event(),
        "DB_LOCK_FILE": tmp_path / "db.lock",
        "HEALTHY_PATH": tmp_path / "healthy",
        "RUN": True,
        "FIRST_START": True,
        "RUN_JOBS_ONCE": True,
        "CONFIG_NEED_GENERATION": True,
        "CERTIFICATES_NEED_DEPLOYMENT": False,
        "task_futures": [],
        "changed_plugins": [],
        "old_changes": {},
        "last_dispatch": None,
        "healthcheck_job_run": True,
        "scheduler_first_start": False,
        "env": {},
        "sleep": _sleep,
        "run_pending": lambda: None,
        "collect": lambda: None,
        "refresh_instance_statuses": lambda: True,
        "note_push_dispatch": lambda changes: noted.append(changes["last_certificates_change"]),
        "rescan_configs_on_reload": lambda: False,
    }
    with pytest.raises(_Stopped):
        exec(compile(ast.unparse(node), str(_MAIN_PATH), "exec"), namespace)
    assert scheduler.passes == 1, "the once jobs were dispatched twice"
    assert noted == [api.metadata["last_certificates_change"]], "the push must be noted for the flags as they are"
    return scheduler.dispatched


OLD = {"certificates_changed": False, "last_certificates_change": "t0"}
RAISED = {"certificates_changed": True, "last_certificates_change": "t1"}


@pytest.mark.parametrize("before", [OLD, {}], ids=["changed before", "fresh install"])
def test_a_certificate_raised_by_a_job_of_the_start_pass_is_deployed_at_once(scheduler_main, tmp_path, before):
    assert _start(scheduler_main, tmp_path, _StartApi(before, RAISED)) == ["deploy-certificates"]


def test_a_certificate_is_deployed_when_the_read_before_the_dispatch_failed(scheduler_main, tmp_path):
    api = _StartApi(OLD, RAISED)
    api.metadata = "the API is restarting"
    assert _start(scheduler_main, tmp_path, api) == ["deploy-certificates"], "once, at the next poll"


def test_a_certificate_flag_raised_before_the_start_is_not_dispatched_at_every_poll(scheduler_main, tmp_path):
    assert _start(scheduler_main, tmp_path, _StartApi(RAISED, RAISED)) == []


def test_a_read_only_start_dispatches_no_deployment(scheduler_main, tmp_path):
    assert _start(scheduler_main, tmp_path, _StartApi(RAISED, RAISED, readonly=True)) == []

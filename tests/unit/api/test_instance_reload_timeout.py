import ast
from pathlib import Path
from types import ModuleType
from unittest.mock import Mock

import pytest

from ApiCaller import instance_replies, unreachable_details
from job_env import reload_timeout
from reload_outcome import busy_refusal, not_attempted_reasons, record_reload_responses

ROOT = Path(__file__).resolve().parents[3]
ROUTER_PATH = ROOT / "src" / "api" / "app" / "routers" / "instances.py"


class _Response:
    def __init__(self, *, status_code, content):
        self.status_code = status_code
        self.content = content


def _load_route(name, api_caller_class=None, db=None):
    tree = ast.parse(ROUTER_PATH.read_text(encoding="utf-8"))
    timeout = next(
        node
        for node in tree.body
        if isinstance(node, ast.Assign) and any(isinstance(target, ast.Name) and target.id == "RELOAD_TIMEOUT" for target in node.targets)
    )
    function = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == name)
    function.decorator_list = []
    answer = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "_reload_answer")
    sizing = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "_reload_read_timeout"]
    module = ModuleType(f"instance_{name}_route")
    module.__dict__.update(
        Depends=lambda _dependency: None,
        JSONResponse=_Response,
        get_api_for_hostname=None,
        get_instances_api_caller=None,
        ApiCaller=api_caller_class,
        instance_replies=instance_replies,
        unreachable_details=unreachable_details,
        get_db=lambda: db,
        record_reload_responses=record_reload_responses,
        not_attempted_reasons=not_attempted_reasons,
        busy_refusal=busy_refusal,
        LOGGER=Mock(),
        environ={},
        reload_timeout=reload_timeout,
    )
    exec(compile(ast.Module(body=[timeout, answer, *sizing, function], type_ignores=[]), str(ROUTER_PATH), "exec"), module.__dict__)  # noqa: S102
    return module.__dict__[name]


def test_broadcast_reload_allows_time_for_nginx_confirmation():
    api_caller = Mock(unreachable=set())
    api_caller.send_to_apis.return_value = (True, {})

    response = _load_route("reload_config")(True, api_caller)

    assert response.status_code == 200
    api_caller.send_to_apis.assert_called_once_with("POST", "/reload?test=yes&read_timeout=30", timeout=(5, 30), response=True)


def test_single_reload_allows_time_for_nginx_confirmation():
    """DEV-2b6: it goes through ApiCaller now, so the busy 503 below is retried rather than reported."""
    api = Mock()
    api_caller = Mock()
    api_caller.send_to_apis.return_value = (True, {})

    response = _load_route("reload_one", lambda apis: api_caller)("bw-1", True, api)

    assert response.status_code == 200
    api_caller.send_to_apis.assert_called_once_with("POST", "/reload?test=yes&read_timeout=30", timeout=(5, 30), response=True)
    api.request.assert_not_called()


def test_a_single_reload_waits_out_a_busy_instance_instead_of_reporting_it_failed(monkeypatch):
    """An instance holding its configuration-swap lock answers 503; that is busy, not broken.

    This route used to call the raw client, which has no retry, so a reload issued while a routine
    cache push held the lock came back 502 with nothing trying again. The fleet endpoint above never
    had that problem because it goes through `ApiCaller`.
    """
    import ApiCaller as api_caller_module

    monkeypatch.setattr(api_caller_module, "sleep", lambda _seconds: None)

    class _BusyThenReady:
        endpoint = "http://bw-1:5000/"

        def __init__(self):
            self.statuses = [503, 200]

        def request(self, _method, _url, files=None, data=None, timeout=None, **_kwargs):
            status = self.statuses.pop(0)
            return True, "", status, {"msg": "busy" if status == 503 else "ok"}

    api = _BusyThenReady()
    response = _load_route("reload_one", api_caller_module.ApiCaller)("bw-1", True, api)

    assert response.status_code == 200, "a 503 from a busy instance must be retried, not reported as a failed reload"
    assert api.statuses == [], "the retry never fired"


class _Db:
    def __init__(self, services):
        self.services = services

    def get_services(self, *, with_drafts=False):
        assert with_drafts, "a draft service is rendered too: it counts for the preflight"
        return [{"id": f"svc-{i}"} for i in range(self.services)]


@pytest.mark.parametrize(("services", "read"), [(0, 30), (10, 30), (20, 60), (40, 120), (200, 120)])
def test_the_broadcast_reload_declares_the_read_timeout_it_waits_for(services, read):
    """The instance sizes its `nginx -t` budget from `?read_timeout=`: without it, a large fleet is refused at 15 s."""
    api_caller = Mock(unreachable=set())
    api_caller.send_to_apis.return_value = (True, {})

    _load_route("reload_config", db=_Db(services))(True, api_caller)

    api_caller.send_to_apis.assert_called_once_with("POST", f"/reload?test=yes&read_timeout={read}", timeout=(5, read), response=True)


@pytest.mark.parametrize(("services", "read"), [(0, 30), (20, 60), (200, 120)])
def test_the_single_reload_declares_the_read_timeout_it_waits_for(services, read):
    api_caller = Mock()
    api_caller.send_to_apis.return_value = (True, {})

    _load_route("reload_one", lambda apis: api_caller, db=_Db(services))("bw-1", True, Mock())

    api_caller.send_to_apis.assert_called_once_with("POST", f"/reload?test=yes&read_timeout={read}", timeout=(5, read), response=True)


def test_an_unreadable_database_sizes_the_reload_at_its_floor():
    class _Broken:
        def get_services(self, *, with_drafts=False):
            raise RuntimeError("database down")

    api_caller = Mock(unreachable=set())
    api_caller.send_to_apis.return_value = (True, {})

    _load_route("reload_config", db=_Broken())(True, api_caller)

    api_caller.send_to_apis.assert_called_once_with("POST", "/reload?test=yes&read_timeout=30", timeout=(5, 30), response=True)


def test_the_declared_value_comes_from_the_service_count_never_from_the_request():
    """The routes take `test` and nothing else: no query parameter can reach the instance's `read_timeout`."""
    for name in ("reload_config", "reload_one"):
        function = next(node for node in ast.parse(ROUTER_PATH.read_text(encoding="utf-8")).body if isinstance(node, ast.FunctionDef) and node.name == name)
        assert [arg.arg for arg in function.args.args] in (["test", "api_caller"], ["hostname", "test", "api"]), name

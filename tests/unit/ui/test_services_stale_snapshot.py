"""A service save made from a stale view of the configuration is refused by the Web UI instead of overwriting a newer one.

``save_config`` replaces the whole ui/api configuration from the snapshot the UI hands it: every ui/api service missing from its
``SERVER_NAME`` is deleted. A save that landed between the UI's read and its write was therefore silently undone. The UI now
reads the configuration token (``GET /global_settings/config_token``) before its first query and sends it back with the save;
the API refuses a save whose token is no longer current (409, nothing written).

Two levels, both against a fake API that behaves like the real one on the token: the model (``Config``) and the routes that
read the token before their first query.

Also here: a service ID that shares a settings prefix with another (``app`` and ``app_api``) is refused (dev ``79a3ad54d``).
"""

import sys
from collections import defaultdict
from concurrent.futures import Future
from pathlib import Path
from unittest.mock import Mock

import pytest
from flask import Flask

from app.api_client import ApiClientError  # type: ignore  (src/ui on path via the ui conftest)
from app.models.config import Config, service_prefix_conflict  # type: ignore

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_save_scope import _FakeData, _import_services_module  # noqa: E402

STALE = "The configuration was modified by another change while this one was being prepared, nothing was saved. Reload it and try again"


class _FakeApi:
    """The part of the API a ``Config`` save talks to, with the semantics of the config token.

    ``rival`` is a callable run once, right after the first read of the configuration: another save landing between the UI's
    snapshot and its write.
    """

    def __init__(self, conf):
        self.conf = dict(conf)
        self.version = 1
        self.saves = []
        self.rival = None
        self.token_reads = 0

    def get_config_token(self):
        self.token_reads += 1
        return f"v{self.version}"

    def get_global_settings(self, *, methods=False, with_drafts=False, global_only=True, full=False, **kwargs):
        services = self.conf["SERVER_NAME"].split()
        conf = dict(self.conf)
        if global_only:
            conf = {key: value for key, value in conf.items() if not any(key.startswith(f"{service}_") for service in services)}
        if self.rival is not None:
            rival, self.rival = self.rival, None
            rival(self)
        return conf

    def save_config(self, config, method, changed=False, draft_settings=None, config_token=None):
        if config_token is not None and config_token != f"v{self.version}":
            raise ApiClientError(STALE, 409)
        self.conf = dict(config)
        self.version += 1
        self.saves.append((config, config_token))
        return {"status": "success", "changed_plugins": []}


def _add_service(api, name):
    """What a competing save does: creates a service and commits."""
    api.conf[f"{name}_SERVER_NAME"] = name
    api.conf[f"{name}_USE_X"] = "no"
    api.conf[f"{name}_IS_DRAFT"] = "no"
    api.conf["SERVER_NAME"] = f"{api.conf['SERVER_NAME']} {name}"
    api.version += 1


def _store():
    return {
        "SERVER_NAME": "base.test",
        "base.test_SERVER_NAME": "base.test",
        "base.test_USE_X": "no",
        "base.test_IS_DRAFT": "no",
        "SOME_GLOBAL": "x",
    }


def _config(api):
    cfg = Config.__new__(Config)  # skip __init__ (avoids the image-only settings.json read)
    cfg._Config__api_client = api
    cfg._Config__data = _FakeData(TO_FLASH=[])
    cfg._Config__ignore_regex_check = False
    cfg.get_plugins_settings = lambda: defaultdict(lambda: {"context": "multisite"})  # type: ignore[method-assign]
    return cfg


OPERATIONS = {
    "edit_service": lambda cfg, **kw: cfg.edit_service("base.test", {"SERVER_NAME": "base.test", "USE_X": "yes"}, **kw),
    "new_service": lambda cfg, **kw: cfg.new_service({"SERVER_NAME": "fresh.test", "USE_X": "yes"}, **kw),
    "delete_service": lambda cfg, **kw: cfg.delete_service("base.test", **kw),
    "edit_global_conf": lambda cfg, **kw: cfg.edit_global_conf({"SOME_GLOBAL": "y"}, **kw),
}


@pytest.mark.parametrize("operation", OPERATIONS)
def test_a_save_refused_as_stale_reports_it_and_keeps_the_rival_service(operation):
    api = _FakeApi(_store())
    api.rival = lambda fake: _add_service(fake, "rival.test")

    message, error = OPERATIONS[operation](_config(api))

    assert error == 1 and "modified by another change" in message, (message, error)
    assert "rival.test" in api.conf["SERVER_NAME"].split()
    assert api.saves == []


@pytest.mark.parametrize("operation", OPERATIONS)
def test_a_save_nobody_overtook_goes_through_with_the_token_read_first(operation):
    api = _FakeApi(_store())

    message, error = OPERATIONS[operation](_config(api))

    assert error == 0, message
    assert api.token_reads == 1
    assert len(api.saves) == 1 and api.saves[0][1] == "v1"


@pytest.mark.parametrize("operation", ["edit_service", "new_service", "edit_global_conf"])
def test_a_token_the_caller_read_is_used_as_given(operation):
    """A route reads the token before its first query and hands it down: the model must not read a newer one."""
    api = _FakeApi(_store())
    api.version = 2

    message, error = OPERATIONS[operation](_config(api), config_token="v1")

    assert error == 1 and "modified by another change" in message
    assert api.token_reads == 0 and api.saves == []


# ------------------------------------------------------------------------------ prefix refusal
@pytest.mark.parametrize(("name", "other"), [("app_api", "app"), ("app", "app_api")], ids=["longer-new", "shorter-new"])
def test_a_service_id_sharing_a_settings_prefix_is_refused_in_both_orders(name, other):
    assert service_prefix_conflict([{"SERVER_NAME": other}], name) == f"Service IDs {name} and {other} share a settings prefix"


def test_unrelated_and_identical_ids_are_not_a_prefix_conflict():
    assert service_prefix_conflict([{"SERVER_NAME": "app.example.com"}, {"SERVER_NAME": "apple.example.com"}], "other.example.com") is None
    assert service_prefix_conflict([{"SERVER_NAME": "app"}], "app") is None  # an existing name is server_name_conflict's business
    assert service_prefix_conflict([{"SERVER_NAME": "app"}], "") is None


def test_new_service_refuses_a_prefix_sharing_id_and_saves_nothing():
    store = _store() | {"app_SERVER_NAME": "app", "app_USE_X": "no", "app_IS_DRAFT": "no", "SERVER_NAME": "base.test app"}
    api = _FakeApi(store)

    message, error = _config(api).new_service({"SERVER_NAME": "app_api", "USE_X": "yes"})

    assert error == 1 and message == "Service IDs app_api and app share a settings prefix"
    assert api.saves == []


# --------------------------------------------------------------------------------------- routes
MODULE = _import_services_module()
SERVICE = "route.example.com"


@pytest.fixture
def routes(monkeypatch):
    app = Flask(__name__)
    app.secret_key = "test"  # nosec B105 - unit test
    data = _FakeData(TO_FLASH=[])
    api = Mock()
    api.readonly = False
    bw_config = Mock()
    bw_config.get_config.return_value = {"SERVER_NAME": SERVICE}
    bw_config.gen_conf.return_value = set()
    order = Mock()  # one parent, so the order of calls across the two mocks can be read
    order.attach_mock(api, "api")
    order.attach_mock(bw_config, "bw")
    monkeypatch.setattr(MODULE, "API_CLIENT", api)
    monkeypatch.setattr(MODULE, "BW_CONFIG", bw_config)
    monkeypatch.setattr(MODULE, "DATA", data)
    monkeypatch.setattr(MODULE, "wait_applying", Mock())
    monkeypatch.setattr(MODULE, "handle_error", lambda message, *_args, **_kwargs: (message, 400))
    monkeypatch.setattr(MODULE, "verify_data_in_form", lambda **_kwargs: True)
    monkeypatch.setattr(MODULE, "is_readonly_request", lambda api_readonly: api_readonly)

    def run_inline(task, *args, **kwargs):
        task(*args, **kwargs)
        future = Future()
        future.set_result(None)
        return future

    monkeypatch.setattr(MODULE, "submit_config_task", run_inline)
    app.add_url_rule("/services/convert", view_func=MODULE.services_convert.__wrapped__, methods=["POST"])
    app.add_url_rule("/services/delete", view_func=MODULE.services_delete.__wrapped__, methods=["POST"])
    app.add_url_rule("/loading", view_func=lambda: "loading", endpoint="loading")
    app.add_url_rule("/services", view_func=lambda: "services", endpoint="services.services_page")
    app.add_url_rule("/services/<string:service>", view_func=lambda service: service, endpoint="services.services_service_page")
    api.get_config_token.return_value = "t1"
    with app.test_client() as client:
        client.api, client.bw, client.order, client.data = api, bw_config, order, data
        yield client


def _names(order):
    return [call[0] for call in order.mock_calls]


def _flash_types(data):
    return [flash["type"] for flash in data.get("TO_FLASH", [])]


@pytest.mark.parametrize("convert_to", ["online", "draft"])
def test_convert_reads_the_token_before_the_services_and_saves_with_it(routes, convert_to):
    routes.api.get_services.return_value = [{"id": SERVICE, "method": "ui", "is_draft": convert_to == "online"}]

    routes.post("/services/convert", data={"services": SERVICE, "convert_to": convert_to})

    names = _names(routes.order)
    assert names.index("api.get_config_token") < names.index("api.get_services")
    assert routes.api.save_config.call_args.kwargs["config_token"] == "t1"


def test_convert_that_loses_the_race_flashes_the_refusal_and_is_not_a_success(routes):
    routes.api.get_services.return_value = [{"id": SERVICE, "method": "ui", "is_draft": True}]
    routes.api.save_config.side_effect = ApiClientError(STALE, 409)

    routes.post("/services/convert", data={"services": SERVICE, "convert_to": "online"})

    assert _flash_types(routes.data) == ["error"]
    assert "modified by another change" in routes.data["TO_FLASH"][0]["content"]
    assert routes.data.get("CONFIG_CHANGED") is not True


def test_delete_reads_the_token_before_the_config_and_saves_with_it(routes):
    routes.api.get_services.return_value = [{"id": SERVICE, "method": "ui", "is_draft": False}]

    routes.post("/services/delete", data={"services": SERVICE})

    names = _names(routes.order)
    assert names.index("api.get_config_token") < names.index("bw.get_config")
    assert routes.bw.gen_conf.call_args.kwargs["config_token"] == "t1"


def test_a_delete_refused_as_stale_deletes_no_drafted_autoconf_service(routes):
    """The autoconf drafts used to be deleted before the save, so a refused save had already destroyed them."""
    routes.api.get_services.return_value = [
        {"id": SERVICE, "method": "ui", "is_draft": False},
        {"id": "auto.example.com", "method": "autoconf", "is_draft": True},
    ]
    routes.bw.gen_conf.return_value = STALE

    routes.post("/services/delete", data={"services": f"{SERVICE},auto.example.com"})

    routes.api.delete_service.assert_not_called()
    assert _flash_types(routes.data) == ["error"]


def test_a_delete_that_goes_through_then_removes_the_drafted_autoconf_service(routes):
    routes.api.get_services.return_value = [
        {"id": SERVICE, "method": "ui", "is_draft": False},
        {"id": "auto.example.com", "method": "autoconf", "is_draft": True},
    ]

    routes.post("/services/delete", data={"services": f"{SERVICE},auto.example.com"})

    names = _names(routes.order)
    assert names.index("bw.gen_conf") < names.index("api.delete_service")
    routes.api.delete_service.assert_called_once_with("auto.example.com")


@pytest.fixture
def form_post(monkeypatch):
    """The service form, POSTed: the task is queued, not run, so its arguments can be read."""
    api = Mock()
    api.readonly = False
    api.get_config_token.return_value = "t1"
    bw_config = Mock()
    bw_config.get_plugins_settings.return_value = {}
    bw_config.get_config.return_value = {"SERVER_NAME": "app.example.com"}
    order = Mock()
    order.attach_mock(api, "api")
    order.attach_mock(bw_config, "bw")
    queued = Mock()
    monkeypatch.setattr(MODULE, "API_CLIENT", api)
    monkeypatch.setattr(MODULE, "BW_CONFIG", bw_config)
    monkeypatch.setattr(MODULE, "DATA", _FakeData(TO_FLASH=[]))
    monkeypatch.setattr(MODULE, "submit_config_task", queued)
    monkeypatch.setattr(MODULE, "is_readonly_request", lambda api_readonly: api_readonly)
    monkeypatch.setattr(MODULE, "translated", lambda key, **variables: f"[{key}]")
    app = Flask(__name__)
    app.secret_key = "test"  # nosec B105 - unit test
    app.register_blueprint(MODULE.services)
    app.add_url_rule("/loading", endpoint="loading", view_func=lambda: "", methods=["GET"])
    return app, queued, order, api


def test_the_service_form_reads_the_token_first_and_queues_the_save_with_it(form_post):
    app, queued, order, _ = form_post

    with app.test_request_context(
        "/services/new?mode=compose", method="POST", data={"csrf_token": "x", "SERVER_NAME": "free.example.com", "OLD_SERVER_NAME": ""}
    ):
        MODULE.services_service_page.__wrapped__("new")

    assert _names(order)[0] == "api.get_config_token"
    assert queued.call_args.kwargs["config_token"] == "t1"


def test_the_service_form_is_not_queued_when_the_token_cannot_be_read(form_post):
    app, queued, _, api = form_post
    api.get_config_token.side_effect = ApiClientError("boom", 500)

    with app.test_request_context(
        "/services/new?mode=compose", method="POST", data={"csrf_token": "x", "SERVER_NAME": "free.example.com", "OLD_SERVER_NAME": ""}
    ):
        MODULE.services_service_page.__wrapped__("new")

    assert not queued.called

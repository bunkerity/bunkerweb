"""Autoconf guards ported from dev (BW-2782): Gateway blank SERVER_NAME, per-object skip, Swarm NodeID, first-token SERVER_NAME, settings ConfigMap keys."""

import re
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _port_helpers import BASE, GATEWAY, K8S, bare_controller  # noqa: E402
from test_config import Config, _Api  # noqa: E402
from test_swarm_controller_gaps import _bare_controller as swarm_bare, _service_obj as swarm_service_obj  # noqa: E402

# the multisite SERVER_NAME regex of src/common/settings.json, applied by the real Database.is_valid_setting
SERVER_NAME_RX = (
    r"^(?!.*\.\.)(?:(?:\b[^\s+\/:A-Z]{1,255}\b|(?:[0-9a-f]{0,4}:){2,7}[0-9a-f]{0,4})(?:\s+(?:\b[^\s+\/:A-Z]{1,255}\b|(?:[0-9a-f]{0,4}:){2,7}[0-9a-f]{0,4}))*)?$"
)


def _warnings(logger):
    return [str(c.args[0]) for c in logger.warning.call_args_list]


def _errors(logger):
    return [str(c.args[0]) for c in logger.error.call_args_list]


# --- a Gateway stream route with an empty or blank bunkerweb.io/SERVER_NAME ------------------------------------


def _gateway():
    controller = bare_controller(GATEWAY.GatewayController)
    controller._settings = {}
    controller._service_protocol = "http"
    controller._reverse_proxy_suffix_start = 1
    controller._get_gateway_annotations = lambda svc: {}
    controller._get_listener_hostnames = lambda svc, protocols=None: []
    controller._get_listener_protocol = lambda svc, hostname, allowed_protocols=None: "TCP"
    controller._get_listener_port = lambda *a, **kw: None
    return controller


@pytest.mark.parametrize("kind", ["TLSRoute", "TCPRoute", "UDPRoute"])
@pytest.mark.parametrize("value", ["", "   ", "\n"])
def test_a_blank_server_name_annotation_is_ignored(kind, value):
    controller = _gateway()
    route = {
        "kind": kind,
        "metadata": {"name": "dns", "namespace": "prod", "annotations": {"bunkerweb.io/SERVER_NAME": value}},
        "spec": {"rules": [{"backendRefs": [{"name": "dns", "port": 53}]}], "hostnames": ["dns.example.com"] if kind == "TLSRoute" else []},
    }

    [service] = controller._to_services(route)

    assert service["SERVER_NAME"]
    assert any("bunkerweb.io/SERVER_NAME" in w for w in _warnings(controller._logger))


# --- one malformed object does not stop the other services ---------------------------------------------------


class _Controller(BASE.Controller):
    def __init__(self):
        self._logger = Mock()

    def _get_controller_services(self):
        raise NotImplementedError

    def _to_services(self, controller_service):
        raise NotImplementedError


def test_one_malformed_object_does_not_stop_the_other_services():
    ctrl = _Controller()
    bad, good = {"metadata": {"name": "bad", "namespace": "prod"}}, {"metadata": {"name": "good", "namespace": "prod"}}

    def to_services(obj):
        if obj is bad:
            raise IndexError("list index out of range")
        return [{"SERVER_NAME": "good.example.com"}]

    ctrl._get_controller_services = lambda: [bad, good]
    ctrl._to_services = to_services

    assert ctrl.get_services() == [{"SERVER_NAME": "good.example.com"}]
    assert any("bad" in e for e in _errors(ctrl._logger))


def test_an_api_error_while_building_services_is_not_read_as_a_missing_object():
    """Skipping the object would make the next save delete its service: a transient API error must fail the apply instead."""
    ctrl = _Controller()

    def to_services(obj):
        raise K8S.ApiException(status=503)

    ctrl._get_controller_services = lambda: [{"metadata": {"name": "a"}}]
    ctrl._to_services = to_services

    with pytest.raises(K8S.ApiException):
        ctrl.get_services()


# --- a Swarm task that has no node yet ------------------------------------------------------------------------


def test_a_swarm_task_without_a_node_is_skipped():
    tasks = [
        {"ID": "pending", "DesiredState": "running", "Status": {"State": "pending"}},
        {"ID": "t", "NodeID": "n", "DesiredState": "running", "Status": {"State": "running"}},
    ]
    service = swarm_service_obj("bw", {"bunkerweb.INSTANCE": "yes"})
    service.tasks = lambda: tasks

    assert [i["name"] for i in swarm_bare()._to_instances(service)] == ["t"]


# --- the first SERVER_NAME token is validated before it joins the global list --------------------------------


class _StrictApi(_Api):
    def validate_setting(self, setting, *, value=None, multisite=False, extra_services=None):
        if setting == "SERVER_NAME" and value is not None and re.search(SERVER_NAME_RX, value) is None:
            return False, "not matching regex: ..."
        return True, ""


def _config(api):
    api.save_config = Mock(return_value=set())
    config = Config("docker", api_client=api)
    config._Config__logger = Mock()
    return config


@pytest.mark.parametrize("bad", ["bad.example.com;", "UPPER.example.com", "x/y"])
def test_a_service_with_an_invalid_first_server_name_is_skipped(bad):
    cfg = _config(_StrictApi())

    assert cfg.apply([{"name": "bw"}], [{"SERVER_NAME": bad, "USE_ANTIBOT": "yes"}, {"SERVER_NAME": "ok.example.com"}]) is True

    cfg._api.save_config.assert_called_once()
    assert cfg._api.save_config.call_args.args[0] == {"SERVER_NAME": "ok.example.com", "MULTISITE": "yes", "ok.example.com_SERVER_NAME": "ok.example.com"}
    assert any(bad in w for w in _warnings(cfg._Config__logger))


def test_an_api_verdict_error_while_validating_the_first_server_name_aborts_the_apply_and_is_retried():
    # the API answers (False, <driver error>) when the lookup itself fails: that is no verdict on the name.
    api = _StrictApi()
    state = {"db_down": True}
    verdict = api.validate_setting

    def validate_setting(setting, **kwargs):
        if setting == "SERVER_NAME" and state["db_down"]:
            return False, "(pymysql.err.OperationalError) (2013, 'Lost connection to MySQL server during query')"
        return verdict(setting, **kwargs)

    api.validate_setting = validate_setting
    cfg = _config(api)
    services = [{"SERVER_NAME": "ok.example.com", "USE_ANTIBOT": "yes"}, {"SERVER_NAME": "other.example.com"}]

    assert cfg.apply([{"name": "bw"}], services) is False

    api.save_config.assert_not_called()
    api.checked_changes.assert_not_called()
    assert any("Lost connection" in e for e in _errors(cfg._Config__logger))
    assert cfg.update_needed([{"name": "bw"}], services) is True

    state["db_down"] = False
    assert cfg.apply([{"name": "bw"}], services) is True

    saved = api.save_config.call_args.args[0]
    assert saved["SERVER_NAME"] == "ok.example.com other.example.com"
    assert saved["ok.example.com_USE_ANTIBOT"] == "yes"


def test_every_verdict_reason_of_is_valid_setting_is_known_to_config():
    # Config tells a verdict on the value from a database error by the reason's prefix: a new reason must be added there.
    source = (Path(__file__).parents[3] / "src" / "common" / "db" / "db_methods" / "config_read.py").read_text()
    body = source.split("def is_valid_setting(", 1)[1].split("def _stored_server_names(", 1)[0]
    reasons = re.findall(r'return False, f?"([^"{]*)', body)
    assert len(reasons) >= 6
    assert all(reason.startswith(Config._SETTING_VERDICTS) for reason in reasons)
    assert "return False, str(e)" in body  # the database error, deliberately not a verdict


# --- settings ConfigMap: keys that own the service list are refused ------------------------------------------


def _kctrl():
    controller = bare_controller(K8S.KubernetesController)
    controller._supported_config_types = ["http"]
    controller._services = []
    controller._ignored_annotations_exact = set()
    controller._ignored_annotation_suffixes = set()
    controller._api = Mock()
    controller._api.validate_setting.return_value = (True, "")
    controller._is_service_present = Mock(return_value=True)
    return controller


def _configmap(data, annotations):
    cm = Mock()
    cm.metadata.annotations = {"bunkerweb.io/CONFIG_TYPE": "settings", **annotations}
    cm.metadata.namespace = "default"
    cm.metadata.name = "s"
    cm.data = data
    return cm


def _get_configs(controller, configmap):
    controller._corev1.list_config_map_for_all_namespaces.return_value.items = [configmap]
    return controller.get_configs()


@pytest.mark.parametrize("key", ["SERVER_NAME", "MULTISITE", "IS_DRAFT"])
def test_a_global_settings_configmap_cannot_set_the_service_structure(key):
    controller = _kctrl()

    extra, _ = _get_configs(controller, _configmap({key: "x.example.com", "USE_ANTIBOT": "captcha"}, {}))

    assert extra == {"USE_ANTIBOT": "captcha"}
    assert any(key in w for w in _warnings(controller._logger))


def test_a_site_settings_configmap_still_sets_the_alias_list_of_its_service():
    controller = _kctrl()
    controller._services = [{"SERVER_NAME": "app.example.com"}]

    extra, _ = _get_configs(
        controller,
        _configmap({"SERVER_NAME": "app.example.com www.example.com"}, {"bunkerweb.io/CONFIG_SITE": "app.example.com"}),
    )

    assert extra == {"app.example.com_SERVER_NAME": "app.example.com www.example.com"}

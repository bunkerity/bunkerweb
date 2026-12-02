"""A failed Gateway API list must never become an authoritative empty roster (dev d00a83c50)."""

from copy import deepcopy
from unittest.mock import Mock

import pytest
from urllib3.exceptions import ReadTimeoutError

from _port_helpers import GATEWAY

ROUTE_PLURALS = ("httproutes", "grpcroutes", "tlsroutes", "tcproutes", "udproutes")
OWNER = "bunkerweb.io/gateway-controller"


def failure(kind):
    if kind == "timeout":
        return ReadTimeoutError(Mock(), "/apis/gateway.networking.k8s.io", "timed out")
    return GATEWAY.ApiException(status=kind, reason="temporary list failure")


class GatewayApi:
    """Serves one owned Gateway and one HTTPRoute; any plural can be switched to an error."""

    def __init__(self):
        self.errors = {}
        self.objects = {
            "gatewayclasses": [{"metadata": {"name": "bw"}, "spec": {"controllerName": OWNER}}],
            "gateways": [
                {
                    "kind": "Gateway",
                    "metadata": {"name": "gw", "namespace": "edge"},
                    "spec": {"gatewayClassName": "bw", "listeners": [{"name": "http", "protocol": "HTTP", "port": 80}]},
                }
            ],
            "httproutes": [
                {
                    "kind": "HTTPRoute",
                    "metadata": {"name": "route", "namespace": "edge"},
                    "spec": {
                        "parentRefs": [{"name": "gw"}],
                        "hostnames": ["owned.example.com"],
                        "rules": [{"backendRefs": [{"name": "backend", "port": 80}]}],
                    },
                }
            ],
        }

    def list_cluster_custom_object(self, group, version, plural, **kwargs):
        error = self.errors.get(plural)
        if error is not None:
            raise error
        return {"items": deepcopy(self.objects.get(plural, []))}


def build(monkeypatch, api, **env):
    monkeypatch.setenv("KUBERNETES_GATEWAY_CONTROLLER", OWNER)
    monkeypatch.delenv("KUBERNETES_GATEWAY_CLASS", raising=False)
    monkeypatch.delenv("NAMESPACES", raising=False)
    monkeypatch.delenv("KUBERNETES_SKIP_FOREIGN_CLASSES", raising=False)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(GATEWAY.client, "CustomObjectsApi", lambda **kwargs: api)
    controller = GATEWAY.GatewayController(api_client=Mock())
    controller._logger = Mock()
    return controller


@pytest.fixture
def api():
    return GatewayApi()


@pytest.mark.parametrize("plural", ("gateways", *ROUTE_PLURALS))
@pytest.mark.parametrize("kind", [500, 429, "timeout"])
def test_failed_discovery_raises_and_keeps_the_last_roster(monkeypatch, api, plural, kind):
    controller = build(monkeypatch, api)
    assert controller._get_controller_services()
    snapshot = deepcopy((controller._gateways_cache, controller._routes_cache))
    error = failure(kind)
    api.errors[plural] = error

    with pytest.raises(type(error)):
        controller.get_services()

    assert (controller._gateways_cache, controller._routes_cache) == snapshot
    api.errors.clear()
    assert [service["SERVER_NAME"] for service in controller.get_services()] == ["owned.example.com"]


@pytest.mark.parametrize("kind", [500, 429, "timeout"])
def test_unreadable_gatewayclasses_never_widen_the_roster(monkeypatch, api, kind):
    controller = build(monkeypatch, api, KUBERNETES_SKIP_FOREIGN_CLASSES="yes")
    api.errors["gatewayclasses"] = failure(kind)

    with pytest.raises(RuntimeError, match="Cannot verify GatewayClass ownership"):
        controller.get_services()


@pytest.mark.parametrize("plural", ("gateways", *ROUTE_PLURALS))
def test_a_missing_resource_is_still_an_empty_list(monkeypatch, api, plural):
    controller = build(monkeypatch, api)
    api.errors[plural] = GATEWAY.ApiException(status=404, reason="Not Found")

    assert controller._list_custom_objects(plural) == []


def test_a_successful_empty_list_can_remove_the_last_service(monkeypatch, api):
    controller = build(monkeypatch, api)
    assert controller.get_services()
    api.objects["httproutes"] = []

    assert controller.get_services() == []


@pytest.mark.parametrize("plural", ("gateways", *ROUTE_PLURALS, "gatewayclasses"))
@pytest.mark.parametrize("kind", [500, 429, "timeout"])
def test_a_transient_startup_probe_failure_aborts_instead_of_disabling_the_resource(monkeypatch, api, plural, kind):
    error = failure(kind)
    api.errors[plural] = error

    with pytest.raises(type(error)):
        build(monkeypatch, api)

    # A restart after the API recovered enables the resource again.
    api.errors.clear()
    controller = build(monkeypatch, api)
    assert plural in controller._resource_versions


def test_a_forbidden_startup_probe_still_disables_only_that_resource(monkeypatch, api):
    api.errors["gatewayclasses"] = GATEWAY.ApiException(status=403, reason="Forbidden")

    controller = build(monkeypatch, api)

    assert "gatewayclasses" not in controller._resource_versions
    assert controller._gateway_api_available is True

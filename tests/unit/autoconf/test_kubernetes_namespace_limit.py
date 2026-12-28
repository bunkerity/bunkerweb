"""With NAMESPACES set, no request leaves it, and what cannot be read in one namespace never silences the others."""

from copy import deepcopy
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

from _port_helpers import GATEWAY, INGRESS, K8S

OWNER = "bunkerweb.io/gateway-controller"
LIMIT = ("apps", "edge")


class Api:
    """CoreV1, NetworkingV1 and CustomObjects in one, recording every request that is not confined to LIMIT."""

    def __init__(self, objects=None):
        self.objects = objects or {}
        self.foreign = []
        self.denied = set()  # (plural, namespace) the Role does not grant
        self.writes = {}

    def _list(self, plural, namespace):
        if namespace not in LIMIT:
            self.foreign.append(("list", plural, namespace))
        if (plural, namespace) in self.denied:
            raise K8S.ApiException(403, "Forbidden")
        return [obj for obj in self.objects.get(plural, []) if _meta_of(obj, "namespace") == namespace]

    def __getattr__(self, call):
        verb, _, rest = call.partition("_")
        if call.endswith("_for_all_namespaces"):
            return lambda *args, **kwargs: self.foreign.append((call,)) or NS(items=[])
        if verb == "list" and rest.startswith("namespaced_"):
            plural = rest.removeprefix("namespaced_") + "s"
            return lambda namespace, **kwargs: NS(items=self._list(plural, namespace))
        raise AttributeError(call)

    def read_namespaced_secret(self, name, namespace, **kwargs):
        if namespace not in LIMIT:
            self.foreign.append(("get", "secret", namespace))
        return NS(data={"tls.crt": "Y3J0", "tls.key": "a2V5"})

    def read_namespaced_service(self, name, namespace, **kwargs):
        if namespace not in LIMIT:
            self.foreign.append(("get", "service", namespace))
        return NS(spec=NS(type="LoadBalancer"), status=NS(load_balancer=NS(ingress=[NS(ip="192.0.2.1", hostname=None)])))

    def list_namespaced_custom_object(self, group, version, namespace, plural, **kwargs):
        return {"items": deepcopy(self._list(plural, namespace))}

    def list_cluster_custom_object(self, group, version, plural, **kwargs):
        if plural != "gatewayclasses":
            self.foreign.append(("list", plural, None))
        return {"items": deepcopy(self.objects.get(plural, []))}

    def patch_cluster_custom_object_status(self, group, version, plural, name, body, **kwargs):
        self.writes[(plural, None, name)] = body["status"]

    def patch_namespaced_custom_object_status(self, group, version, namespace, plural, name, body, **kwargs):
        if namespace not in LIMIT:
            self.foreign.append(("patch", plural, namespace))
        self.writes[(plural, namespace, name)] = body["status"]

    def patch_namespaced_ingress_status(self, name, namespace, body, **kwargs):
        if namespace not in LIMIT:
            self.foreign.append(("patch", "ingresses", namespace))
        self.writes[("ingresses", namespace, name)] = body["status"]


def _meta_of(obj, key):
    return obj["metadata"].get(key) if isinstance(obj, dict) else getattr(obj.metadata, key)


def _object(kind, namespace, name, spec):
    return {"kind": kind, "metadata": {"name": name, "namespace": namespace, "generation": 1, "resourceVersion": "1"}, "spec": spec}


def _gateway_object(namespace, name, *listeners):
    return _object("Gateway", namespace, name, {"gatewayClassName": "ours", "listeners": list(listeners)})


def _route(name, backends, parent=None):
    spec = {"hostnames": [f"{name}.example.com"], "parentRefs": [parent or {"name": "gw"}]}
    spec["rules"] = [{"matches": [{"path": {"value": f"/{index}"}}], "backendRefs": [backend]} for index, backend in enumerate(backends)]
    return _object("HTTPRoute", "edge", name, spec)


HTTP = {"name": "http", "protocol": "HTTP", "port": 80}


def _https(name, hostname, namespace):
    return {"name": name, "protocol": "HTTPS", "port": 443, "hostname": hostname, "tls": {"certificateRefs": [{"name": "tls", "namespace": namespace}]}}


def _setup(monkeypatch, cls, api):
    monkeypatch.setenv("NAMESPACES", " ".join(LIMIT))
    monkeypatch.setenv("BUNKERWEB_NAMESPACE", "bunkerweb")
    for name in ("KUBERNETES_GATEWAY_CLASS", "KUBERNETES_INGRESS_CLASS", "KUBERNETES_SKIP_FOREIGN_CLASSES", "KUBERNETES_GATEWAY_CONTROLLER"):
        monkeypatch.delenv(name, raising=False)
    for name in ("CoreV1Api", "NetworkingV1Api", "CustomObjectsApi"):
        monkeypatch.setattr(K8S.client, name, lambda **kwargs: api)
    controller = cls(api_client=Mock())
    controller._logger = Mock()
    return controller


def _gateway_controller(monkeypatch, gateways, routes):
    classes = [{"metadata": {"name": "ours", "generation": 1}, "spec": {"controllerName": OWNER}}]
    api = Api({"gatewayclasses": classes, "gateways": gateways, "httproutes": routes})
    controller = _setup(monkeypatch, GATEWAY.GatewayController, api)
    return controller, api


def _reconcile(controller, routes):
    controller._reconcile_status(True, controller._gateways_cache.copy(), routes)


def _resolved(parent):
    return next((c["status"], c["reason"]) for c in parent["conditions"] if c["type"] == "ResolvedRefs")


def test_the_gateway_controller_never_leaves_the_watched_namespaces(monkeypatch):
    gateway = _gateway_object("edge", "gw", HTTP, _https("out", "mixed.example.com", "certs"), _https("in", "inside.example.com", "apps"))
    routes = [
        _route("mixed", [{"name": "web", "port": 80}, {"name": "other", "namespace": "infra", "port": 80}]),
        _route("inside", [{"name": "web", "namespace": "apps", "port": 80}]),
    ]
    # Stored before NAMESPACES was narrowed: it must not survive as if still verified.
    routes[0]["status"] = {"parents": [{"parentRef": {"name": "gw"}, "controllerName": OWNER, "conditions": [{"type": "ResolvedRefs", "status": "True"}]}]}
    controller, api = _gateway_controller(monkeypatch, [gateway], routes)
    api.objects["services"] = [NS(metadata=NS(namespace=namespace, name="web")) for namespace in LIMIT]

    listed = controller._get_controller_services()
    services = [service for route in listed for service in controller._to_services(route)]
    for watcher in controller._get_watchers().values():
        watcher(limit=1)
    _reconcile(controller, listed)

    assert api.foreign == []
    assert {service["SERVER_NAME"]: "USE_CUSTOM_SSL" in service for service in services} == {"mixed.example.com": False, "inside.example.com": True}
    mixed = api.writes[("httproutes", "edge", "mixed")]["parents"][0]
    assert _resolved(mixed) == ("Unknown", "BackendsUnchecked")
    assert any("infra/other" in c["message"] and "NAMESPACES" in c["message"] for c in mixed["conditions"])
    assert _resolved(api.writes[("httproutes", "edge", "inside")]["parents"][0]) == ("True", "ResolvedRefs")
    listeners = {listener["name"]: _resolved(listener) for listener in api.writes[("gateways", "edge", "gw")]["listeners"]}
    assert listeners == {"http": ("True", "ResolvedRefs"), "in": ("True", "ResolvedRefs"), "out": ("False", "RefNotPermitted")}


def test_a_refused_service_listing_leaves_the_other_namespaces_resolved(monkeypatch):
    routes = [_route("refused", [{"name": "web", "namespace": "apps", "port": 80}]), _route("gone", [{"name": "gone", "port": 80}])]
    controller, api = _gateway_controller(monkeypatch, [_gateway_object("edge", "gw", HTTP)], routes)
    listed = controller._get_controller_services()
    api.denied = {("services", "apps")}

    _reconcile(controller, listed)

    assert _resolved(api.writes[("httproutes", "edge", "refused")]["parents"][0]) == ("Unknown", "BackendsUnchecked")
    assert _resolved(api.writes[("httproutes", "edge", "gone")]["parents"][0]) == ("False", "BackendNotFound")


def test_a_refused_gateway_listing_leaves_the_other_namespaces_reported(monkeypatch):
    gateways = [_gateway_object("edge", "gw", HTTP), _gateway_object("apps", "gw", HTTP)]
    routes = [_route("here", []), _route("both", [], {"name": "gw", "namespace": "apps"})]
    routes[1]["spec"]["parentRefs"].append({"name": "gw"})
    controller, api = _gateway_controller(monkeypatch, gateways, routes)
    listed = controller._get_controller_services()
    api.denied = {("gateways", "apps")}

    _reconcile(controller, listed)

    assert ("gateways", "edge", "gw") in api.writes and ("httproutes", "edge", "here") in api.writes
    # One parent of "both" could not be read: writing would drop its stored entry.
    assert ("httproutes", "edge", "both") not in api.writes
    assert ("gateways", "apps", "gw") not in api.writes


def _ingress(namespace):
    backend = NS(service=NS(name="web", port=NS(name="http", number=None)))
    spec = NS(
        ingress_class_name=None,
        rules=[NS(host=f"{namespace}.example.com", http=NS(paths=[NS(path="/", backend=backend)]))],
        tls=[NS(hosts=[f"{namespace}.example.com"], secret_name="tls")],
    )
    return NS(metadata=NS(namespace=namespace, name="ing", annotations={}), spec=spec)


def test_the_ingress_controller_never_leaves_the_watched_namespaces(monkeypatch):
    api = Api({"ingresss": [_ingress(namespace) for namespace in LIMIT]})
    controller = _setup(monkeypatch, INGRESS.IngressController, api)

    for ingress in controller._get_controller_services():
        controller._to_services(ingress)
    for watcher in controller._get_watchers().values():
        watcher(limit=1)
    controller._maybe_patch_status()

    assert api.foreign == []


@pytest.mark.parametrize("namespaces, expected", [(None, ["192.0.2.1"]), (["bunkerweb"], ["192.0.2.1"]), (["apps"], None)])
def test_the_published_address_is_read_only_inside_the_watched_namespaces(monkeypatch, namespaces, expected):
    api = Api()
    controller = _setup(monkeypatch, INGRESS.IngressController, api)
    controller._namespaces = namespaces

    assert controller._get_loadbalancer_ip("bunkerweb", "bunkerweb") == expected


def test_a_refused_ingress_listing_does_not_withhold_the_address_of_the_others(monkeypatch):
    api = Api({"ingresss": [_ingress(namespace) for namespace in LIMIT]})
    controller = _setup(monkeypatch, INGRESS.IngressController, api)
    controller._get_controller_services()
    api.denied = {("ingresss", "apps")}

    controller._patch_controller_status(["192.0.2.1"])

    assert list(api.writes) == [("ingresses", "edge", "ing")]
    assert controller._owned_ingress_keys == {("apps", "ing"), ("edge", "ing")}
    with pytest.raises(K8S.ApiException):
        controller._get_controller_services()  # discovery still refuses to shrink

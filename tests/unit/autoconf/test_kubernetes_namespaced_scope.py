"""With NAMESPACES set, the controllers ask the API server for those namespaces only, so a Role per namespace is enough."""

import sys
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _port_helpers import BASE, GATEWAY, INGRESS, K8S, bare_controller  # noqa: F401

PLURALS = ("gateways", "httproutes", "grpcroutes", "tlsroutes", "tcproutes", "udproutes", "gatewayclasses")


def _meta(namespace, name="x", **extra):
    return NS(metadata=NS(namespace=namespace, name=name, annotations={}, **extra), spec=None)


def _per_namespace(*args, **kwargs):
    return NS(items=[_meta(args[0])])


def _ingress(namespaces):
    controller = bare_controller(INGRESS.IngressController)
    del controller._get_controller_services  # the helper stubs it out
    controller._namespaces = namespaces
    controller._networkingv1 = Mock()
    controller._ingress_class = ""
    controller._ingress_classes_readable = False
    return controller


def _gateway(namespaces):
    controller = bare_controller(GATEWAY.GatewayController)
    controller._namespaces = namespaces
    controller._custom_objects = Mock()
    controller._gateway_api_group = "gateway.networking.k8s.io"
    controller._gateway_api_version = "v1"
    controller._gateway_api_available = True
    controller._resource_versions = {plural: "v1" for plural in PLURALS}
    controller._gateway_classes_readable = False
    controller._status_enabled = True
    return controller


def test_discovery_lists_each_watched_namespace_once_and_never_the_cluster():
    # "a-b" sorts before "a" in a cluster-wide list, whose keys are namespace/name.
    controller = _ingress(["b", "a", "a-b", "a"])
    controller._supported_config_types = []
    for listing in ("list_namespaced_pod", "list_namespaced_config_map"):
        getattr(controller._corev1, listing).side_effect = _per_namespace
    controller._networkingv1.list_namespaced_ingress.side_effect = _per_namespace

    controller._get_controller_instances()
    controller.get_configs()
    ingresses = controller._get_controller_services()

    assert [ingress.metadata.namespace for ingress in ingresses] == ["a", "a-b", "b"]
    for listing in (controller._corev1.list_namespaced_pod, controller._corev1.list_namespaced_config_map, controller._networkingv1.list_namespaced_ingress):
        assert [call.args for call in listing.call_args_list] == [("a-b",), ("a",), ("b",)]
        assert all(call.kwargs == {"watch": False, "_request_timeout": (10, 60)} for call in listing.call_args_list)
    controller._corev1.list_pod_for_all_namespaces.assert_not_called()
    controller._corev1.list_config_map_for_all_namespaces.assert_not_called()
    controller._networkingv1.list_ingress_for_all_namespaces.assert_not_called()


def test_one_refused_namespace_aborts_discovery_instead_of_shrinking_it():
    controller = _ingress(["a", "b"])
    controller._networkingv1.list_namespaced_ingress.side_effect = [NS(items=[_meta("a")]), K8S.ApiException(403, "Forbidden")]
    with pytest.raises(K8S.ApiException):
        controller._get_controller_services()


def test_ingress_watches_are_per_namespace_except_the_cluster_scoped_class():
    controller = _ingress(["a", "b"])
    controller._ingress_classes_readable = True
    watchers = controller._get_watchers()
    kinds = ("pod", "ingress", "configmap", "service", "secret")
    assert set(watchers) == {f"{kind}.{namespace}" for kind in kinds for namespace in "ab"} | {"ingressclass"}
    for watcher in watchers.values():
        watcher(limit=1)
    for listing in ("list_namespaced_pod", "list_namespaced_config_map", "list_namespaced_service", "list_namespaced_secret"):
        assert [call.args for call in getattr(controller._corev1, listing).call_args_list] == [("a",), ("b",)]
    assert [call.args for call in controller._networkingv1.list_namespaced_ingress.call_args_list] == [("a",), ("b",)]
    assert [call for call in controller._corev1.mock_calls if "for_all_namespaces" in call[0]] == []
    assert watchers["ingressclass"] is controller._networkingv1.list_ingress_class


@pytest.mark.parametrize("namespaces", [None, []])
def test_without_namespaces_the_watches_are_the_cluster_wide_ones(namespaces):
    controller = _ingress(namespaces)
    assert controller._get_watchers() == {
        "pod": controller._corev1.list_pod_for_all_namespaces,
        "ingress": controller._networkingv1.list_ingress_for_all_namespaces,
        "configmap": controller._corev1.list_config_map_for_all_namespaces,
        "service": controller._corev1.list_service_for_all_namespaces,
        "secret": controller._corev1.list_secret_for_all_namespaces,
    }


def test_gateway_lists_and_watches_are_per_namespace_except_gatewayclasses():
    controller = _gateway(["b", "a"])
    api = controller._custom_objects
    api.list_namespaced_custom_object.side_effect = lambda group, version, namespace, plural, **kwargs: {"items": [namespace]}

    assert controller._list_custom_objects("httproutes") == ["a", "b"]
    watchers = controller._get_watchers()
    assert {"gateway.a", "gateway.b", "udproute.b", "gatewayclass", "pod.a", "secret.b"} <= set(watchers)
    assert "gateway" not in watchers and "pod" not in watchers
    api.list_namespaced_custom_object.reset_mock()
    watchers["gateway.b"](watch=True)
    api.list_namespaced_custom_object.assert_called_once_with("gateway.networking.k8s.io", "v1", "b", "gateways", watch=True)
    api.list_cluster_custom_object.assert_not_called()
    watchers["gatewayclass"](watch=True)
    api.list_cluster_custom_object.assert_called_once_with("gateway.networking.k8s.io", "v1", "gatewayclasses", watch=True)


def test_crd_detection_needs_no_cluster_wide_right_on_namespaced_resources():
    controller = _gateway(["a", "b"])
    api = controller._custom_objects

    def namespaced(group, version, namespace, plural, **kwargs):
        # No RoleBinding in "a": the resource still exists, and listing it must fail later rather than read as empty.
        if namespace == "a":
            raise K8S.ApiException(403, "Forbidden")
        return {"items": []}

    api.list_namespaced_custom_object.side_effect = namespaced
    assert set(controller._detect_resource_versions()) == set(PLURALS)
    assert [call.args[2] for call in api.list_cluster_custom_object.call_args_list] == ["gatewayclasses"]
    with pytest.raises(K8S.ApiException):
        controller._list_custom_objects("httproutes")


def test_crd_refused_in_every_namespace_is_left_out():
    controller = _gateway(["a"])
    controller._custom_objects.list_namespaced_custom_object.side_effect = K8S.ApiException(403, "Forbidden")
    assert set(controller._detect_resource_versions()) == {"gatewayclasses"}


def test_backends_are_looked_up_in_the_watched_namespaces_only():
    controller = _gateway(["edge", "apps"])
    controller._corev1.list_namespaced_service.side_effect = lambda namespace, **kwargs: NS(items=[_meta(namespace, "here")])
    routes = [
        {
            "metadata": {"namespace": "edge"},
            "spec": {"rules": [{"backendRefs": [{"name": "here"}, {"name": "gone", "namespace": "apps"}, {"name": "far", "namespace": "infra"}]}]},
        }
    ]

    assert controller._missing_backends(routes) == {("apps", "gone")}
    assert [call.args for call in controller._corev1.list_namespaced_service.call_args_list] == [("apps",), ("edge",)]
    controller._corev1.list_service_for_all_namespaces.assert_not_called()

    controller._corev1.list_namespaced_service.side_effect = K8S.ApiException(403, "Forbidden")
    unchecked = set()
    assert controller._missing_backends(routes, unchecked) == set()
    assert unchecked == {("edge", "here"), ("apps", "gone")}

"""BW-2782: autoconf guards (Gateway empty SERVER_NAME, per-object skip, Swarm NAMESPACES and NodeID, first-token SERVER_NAME, settings ConfigMap keys)."""

import logging

import pytest
from _autoconf_helpers import attach_log
from gateway_fakes import backend, gw, route, served
from kubernetes.client.exceptions import ApiException
from test_swarm_controller_labels import build as swarm_build, service as swarm_service, swarm_config, swarm_env  # noqa: F401


def stream_gateway(protocol):
    return gw(listeners=[{"name": "raw", "port": 9000, "protocol": protocol}])


# --- R3: a Gateway route with an empty or blank bunkerweb.io/SERVER_NAME ----------------------------------


@pytest.mark.parametrize(("kind", "protocol"), [("TLSRoute", "TLS"), ("TCPRoute", "TCP"), ("UDPRoute", "UDP")])
@pytest.mark.parametrize("value", ["", "   ", "\n"])
def test_a_blank_server_name_annotation_falls_back_to_the_route_default(gateway_build, kind, protocol, value):
    ctrl = gateway_build()
    log = attach_log(ctrl)
    listener = {"name": "raw", "port": 9000, "protocol": protocol}
    if protocol == "TLS":
        listener["tls"] = {"mode": "Passthrough"}
    r = route(kind, name="dns", rules=[{"backendRefs": [backend("dns", 53)]}], annotations={"bunkerweb.io/SERVER_NAME": value})
    served(ctrl, [gw(listeners=[listener])], r)

    [svc] = ctrl._to_services(r)

    assert svc["SERVER_NAME"] == f"dns.prod.{protocol.lower()}"
    assert log.has("bunkerweb.io/SERVER_NAME", logging.WARNING)


def test_one_malformed_object_does_not_stop_the_other_services(gateway_build):
    ctrl = gateway_build()
    log = attach_log(ctrl)
    bad, good = {"metadata": {"name": "bad", "namespace": "prod"}}, {"metadata": {"name": "good", "namespace": "prod"}}

    def to_services(obj):
        if obj is bad:
            raise IndexError("list index out of range")
        return [{"SERVER_NAME": "good.example.com"}]

    ctrl._get_controller_services = lambda: [bad, good]
    ctrl._to_services = to_services

    assert ctrl.get_services() == [{"SERVER_NAME": "good.example.com"}]
    assert log.has("bad", logging.ERROR)


def test_an_api_error_while_building_services_is_not_read_as_a_missing_object(gateway_build):
    """Skipping the object would make the next save delete its service: a transient API error must fail the apply instead."""
    ctrl = gateway_build()

    def to_services(obj):
        raise ApiException(status=503)

    ctrl._get_controller_services = lambda: [{"metadata": {"name": "a"}}]
    ctrl._to_services = to_services

    with pytest.raises(ApiException):
        ctrl.get_services()


# --- R4: Swarm configs honour NAMESPACES ----------------------------------------------------------------


def test_swarm_configs_of_other_namespaces_are_ignored(swarm_env, fake_db):  # noqa: F811
    """QAR Q8"""
    swarm_env.setenv("NAMESPACES", "prod")
    cfgs = [
        swarm_config("mine", {"bunkerweb.CONFIG_TYPE": "http", "bunkerweb.NAMESPACE": "prod"}, b"mine"),
        swarm_config("other", {"bunkerweb.CONFIG_TYPE": "http", "bunkerweb.NAMESPACE": "dev"}, b"other"),
        swarm_config("none", {"bunkerweb.CONFIG_TYPE": "http"}, b"none"),
    ]
    ctrl = swarm_build(configs=cfgs)

    assert ctrl.get_configs()["http"] == {"mine": b"mine"}
    assert ctrl._SwarmController__swarm_configs == ["id-mine"]


def test_swarm_configs_are_all_read_without_a_namespace_scope(swarm_env, fake_db):  # noqa: F811
    cfgs = [
        swarm_config("mine", {"bunkerweb.CONFIG_TYPE": "http", "bunkerweb.NAMESPACE": "prod"}, b"mine"),
        swarm_config("none", {"bunkerweb.CONFIG_TYPE": "http"}, b"none"),
    ]
    ctrl = swarm_build(configs=cfgs)

    assert ctrl.get_configs()["http"] == {"mine": b"mine", "none": b"none"}


def test_a_swarm_task_without_a_node_is_skipped(swarm_env):  # noqa: F811
    tasks = [
        {"ID": "pending", "DesiredState": "running", "Status": {"State": "pending"}},
        {"ID": "t", "NodeID": "n", "DesiredState": "running", "Status": {"State": "running"}},
    ]
    bw = swarm_service("bw", {"bunkerweb.INSTANCE": "yes"}, env=[], tasks=tasks, sid="bw1")
    ctrl = swarm_build({"bunkerweb.INSTANCE": [bw]})

    assert [i["name"] for i in ctrl.get_instances()] == ["t"]

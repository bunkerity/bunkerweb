"""BW-2782: autoconf guards (Gateway empty SERVER_NAME, per-object skip, Swarm NAMESPACES and NodeID, first-token SERVER_NAME, settings ConfigMap keys)."""

import logging

import pytest
from _autoconf_helpers import attach_log
from gateway_fakes import backend, gw, route, served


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

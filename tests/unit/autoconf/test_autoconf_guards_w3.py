"""BW-2782: autoconf guards (Gateway empty SERVER_NAME, per-object skip, Swarm NAMESPACES and NodeID, first-token SERVER_NAME, settings ConfigMap keys)."""

import logging
import re
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from _autoconf_helpers import attach_log
from gateway_fakes import backend, gw, route, served
from kubernetes import client as k
from kubernetes.client.exceptions import ApiException
from test_kubernetes_controller_core import K8s, cm, configmaps
from test_swarm_controller_labels import build as swarm_build, service as swarm_service, swarm_config, swarm_env  # noqa: F401

from Config import Config

# the multisite SERVER_NAME regex of src/common/settings.json, applied by the real Database.is_valid_setting
SERVER_NAME_RX = (
    r"^(?!.*\.\.)(?:(?:\b[^\s+\/:A-Z]{1,255}\b|(?:[0-9a-f]{0,4}:){2,7}[0-9a-f]{0,4})(?:\s+(?:\b[^\s+\/:A-Z]{1,255}\b|(?:[0-9a-f]{0,4}:){2,7}[0-9a-f]{0,4}))*)?$"
)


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


# --- the first SERVER_NAME token is validated before it joins the global list --------------------------------


@pytest.fixture
def strict_db(fake_db):
    original = fake_db.is_valid_setting

    def is_valid_setting(setting, value=None, **kwargs):
        if setting == "SERVER_NAME" and value is not None and re.search(SERVER_NAME_RX, value) is None:
            return False, "not matching regex"
        return original(setting, value=value, **kwargs)

    fake_db.is_valid_setting = is_valid_setting
    return fake_db


@pytest.mark.parametrize("bad", ["bad.example.com;", "UPPER.example.com", "x/y"])
def test_a_service_with_an_invalid_first_server_name_is_skipped(strict_db, bad):
    cfg = Config("docker")
    log = attach_log(SimpleNamespace(_logger=cfg._Config__logger))

    assert cfg.apply([{"name": "bw"}], [{"SERVER_NAME": bad, "USE_ANTIBOT": "yes"}, {"SERVER_NAME": "ok.example.com"}]) is True

    assert strict_db.saved_configs == [{"SERVER_NAME": "ok.example.com", "MULTISITE": "yes", "ok.example.com_SERVER_NAME": "ok.example.com"}]
    assert log.has(bad, logging.WARNING)


def test_a_database_error_while_validating_the_first_server_name_aborts_the_apply_and_is_retried(fake_db):
    # is_valid_setting answers (False, <driver error>) when the lookup itself fails: that is no verdict on the name.
    original = fake_db.is_valid_setting
    state = {"db_down": True}

    def is_valid_setting(setting, value=None, **kwargs):
        if setting == "SERVER_NAME" and state["db_down"]:
            return False, "(pymysql.err.OperationalError) (2013, 'Lost connection to MySQL server during query')"
        return original(setting, value=value, **kwargs)

    fake_db.is_valid_setting = is_valid_setting
    cfg = Config("docker")
    log = attach_log(SimpleNamespace(_logger=cfg._Config__logger))
    services = [{"SERVER_NAME": "ok.example.com", "USE_ANTIBOT": "yes"}, {"SERVER_NAME": "other.example.com"}]

    assert cfg.apply([{"name": "bw"}], services) is False

    assert fake_db.saved_configs == []
    assert fake_db.checked == []
    assert log.has("Lost connection", logging.ERROR)
    assert cfg.update_needed([{"name": "bw"}], services) is True

    state["db_down"] = False
    assert cfg.apply([{"name": "bw"}], services) is True

    assert len(fake_db.saved_configs) == 1
    assert fake_db.saved_configs[0]["SERVER_NAME"] == "ok.example.com other.example.com"
    assert fake_db.saved_configs[0]["ok.example.com_USE_ANTIBOT"] == "yes"


# --- settings ConfigMap: keys that own the service list are refused ------------------------------------------


@pytest.fixture
def kctrl(k8s_env, fake_db):
    fake_db.is_valid_setting = lambda *_a, **_k: (True, "")
    c = K8s()
    c._corev1 = MagicMock(name="corev1")
    return c


@pytest.mark.parametrize("key", ["SERVER_NAME", "MULTISITE", "IS_DRAFT"])
def test_a_global_settings_configmap_cannot_set_the_service_structure(kctrl, key):
    configmaps(kctrl, cm("s", {key: "x.example.com", "USE_ANTIBOT": "captcha"}, {"bunkerweb.io/CONFIG_TYPE": "settings"}))
    log = attach_log(kctrl)

    extra, _ = kctrl.get_configs()

    assert extra == {"USE_ANTIBOT": "captcha"}
    assert log.has(key, logging.WARNING)


def test_a_site_settings_configmap_still_sets_the_alias_list_of_its_service(kctrl):
    kctrl._services = [{"SERVER_NAME": "app.example.com"}]
    configmaps(
        kctrl,
        cm("s", {"SERVER_NAME": "app.example.com www.example.com"}, {"bunkerweb.io/CONFIG_TYPE": "settings", "bunkerweb.io/CONFIG_SITE": "app.example.com"}),
    )

    extra, _ = kctrl.get_configs()

    assert extra == {"app.example.com_SERVER_NAME": "app.example.com www.example.com"}


def test_every_verdict_reason_of_is_valid_setting_is_known_to_config():
    # Config tells a verdict on the value from a database error by the reason's prefix: a new reason must be added there.
    source = (Path(__file__).parents[3] / "src" / "common" / "db" / "Database.py").read_text()
    body = source.split("def is_valid_setting(", 1)[1].split("def initialize_db(", 1)[0]
    reasons = re.findall(r'return False, f?"([^"{]*)', body)
    assert len(reasons) >= 6
    assert all(reason.startswith(Config._SETTING_VERDICTS) for reason in reasons)
    assert "return False, str(e)" in body  # the database error, deliberately not a verdict


_ = k  # kubernetes client kept importable for the shared fixtures

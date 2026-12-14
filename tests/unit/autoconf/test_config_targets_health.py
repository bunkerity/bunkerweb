"""Compare configuration targets, retaining 1.7 instance credential reconciliation."""

from copy import deepcopy
from types import SimpleNamespace as NS

import pytest
from _port_helpers import GATEWAY, INGRESS, bare_controller
from test_config import Config, _Api
from test_docker_controller_custom_config_validation import DockerController
from test_kubernetes_instance_health import _pod
from test_swarm_controller_gaps import _bare_controller


@pytest.fixture(params=["docker", "swarm", "ingress", "gateway"])
def instances(request):
    if request.param == "docker":
        container = NS(name="bw", status="running", health="healthy", attrs={"Config": {"Env": ["API_HTTP_PORT=5000"]}})
        return DockerController._to_instances(None, container)
    if request.param == "swarm":
        service = NS(
            id="svc",
            name="bw",
            attrs={"Spec": {"Mode": {"Global": {}}, "TaskTemplate": {"ContainerSpec": {"Env": ["API_HTTP_PORT=5000"]}}}},
            tasks=lambda: [{"ID": "task", "NodeID": "node", "DesiredState": "running", "Status": {"State": "running"}}],
        )
        return _bare_controller()._to_instances(service)
    cls = INGRESS.IngressController if request.param == "ingress" else GATEWAY.GatewayController
    return bare_controller(cls)._to_instances(_pod())


@pytest.fixture
def baseline(instances):
    api = _Api()
    cfg = Config("docker", api_client=api)
    services = [{"SERVER_NAME": "app.example", "USE_ANTIBOT": "captcha"}]
    assert cfg.apply(instances, services, first=True)
    for call in (api.update_instances, api.save_config, api.checked_changes):
        call.reset_mock()
    return cfg, api, services


@pytest.mark.parametrize("healthy", [False, True])
def test_health_only_change_does_not_publish(baseline, instances, healthy):
    cfg, api, services = baseline
    initial = deepcopy(instances)
    initial[0]["health"] = not healthy
    assert cfg.apply(initial, services, first=True)
    for call in (api.update_instances, api.save_config, api.checked_changes):
        call.reset_mock()
    changed = deepcopy(instances)
    changed[0]["health"] = healthy
    assert cfg.update_needed(changed, services) is False
    assert cfg.apply(changed, services)
    api.update_instances.assert_not_called()
    api.save_config.assert_not_called()
    api.checked_changes.assert_not_called()


@pytest.mark.parametrize("field", ["add", "remove", "hostname", "API_HTTP_PORT", "API_LISTEN_HTTPS", "API_HTTPS_PORT", "API_SERVER_NAME", "API_TOKEN"])
def test_real_target_change_publishes_and_converges(baseline, instances, field):
    cfg, api, services = baseline
    changed = deepcopy(instances)
    if field == "add":
        changed.append(dict(changed[0], hostname="other"))
    elif field == "remove":
        changed = []
    elif field == "hostname":
        changed[0][field] = "other"
    else:
        changed[0]["env"][field] = {
            "API_HTTP_PORT": "5001",
            "API_LISTEN_HTTPS": "yes",
            "API_HTTPS_PORT": "5444",
            "API_SERVER_NAME": "other",
            "API_TOKEN": "new-token",
        }[field]
    assert cfg.update_needed(changed, services)
    assert cfg.apply(changed, services)
    api.update_instances.assert_called_once_with(changed, "autoconf", changed=False)
    assert api.checked_changes.call_args.args[0] == ["instances"]
    assert cfg.update_needed(changed, services) is False
    assert cfg.apply(changed, services)
    assert api.checked_changes.call_count == 1


def test_order_defaults_and_irrelevant_env_do_not_publish(baseline, instances):
    cfg, api, services = baseline
    pair = instances + [dict(instances[0], hostname="other")]
    assert cfg.apply(pair, services)
    api.checked_changes.reset_mock()
    changed = deepcopy(pair[::-1])
    for instance in changed:
        instance["env"].update(API_HTTP_PORT=5000, API_LISTEN_HTTPS="no", API_HTTPS_PORT="5443", API_SERVER_NAME="bwapi", SECURITY_MODE="detect")
    assert cfg.update_needed(changed, services) is False
    assert cfg.apply(changed, services)
    api.checked_changes.assert_not_called()


def test_health_change_does_not_swallow_service_or_forced_revalidation(baseline, instances):
    cfg, api, services = baseline
    changed = deepcopy(instances)
    changed[0]["health"] = False
    services = [dict(services[0], USE_ANTIBOT="no")]
    assert cfg.update_needed(changed, services)
    assert cfg.apply(changed, services)
    assert api.checked_changes.call_args.args[0] == ["services", "config"]
    api.update_instances.assert_not_called()
    assert cfg.update_needed(changed, services) is False
    api.validate_setting = lambda setting, *args, **kwargs: (setting == "SERVER_NAME", "unsupported")
    assert cfg.apply(changed, services, force=True)
    assert api.checked_changes.call_args.args[0] == ["config"]

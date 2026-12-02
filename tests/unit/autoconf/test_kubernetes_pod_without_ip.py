"""A pod without an IP is not an instance yet, and must not summon stale rows (dev 7a321c3f6, 63eb312eb)."""

from types import SimpleNamespace as NS
from typing import Optional
from unittest.mock import Mock

import pytest

from _port_helpers import bare_controller


def _pod(ip: Optional[str] = "10.0.0.5", container="bunkerweb"):
    return NS(
        metadata=NS(name="bw-0", namespace="prod", deletion_timestamp=None),
        spec=NS(containers=[NS(name=container, env=[])]),
        status=NS(
            pod_ip=ip,
            phase="Running",
            conditions=[NS(type="Ready", status="True")],
            container_statuses=[NS(name=container, state=NS(running=NS()))],
        ),
    )


def _controller(pods, *, fqdn=True, rows=()):
    controller = bare_controller()
    controller._use_fqdn = fqdn
    controller._first_start = True
    controller._get_controller_instances = lambda: list(pods)
    controller._api = Mock()
    controller._api.get_instances = Mock(return_value=list(rows))
    return controller


@pytest.mark.parametrize("fqdn", [True, False])
@pytest.mark.parametrize("container", ["bunkerweb", "sidecar"])
@pytest.mark.parametrize("ip", [None, ""])
def test_a_pod_without_ip_is_not_registered_under_its_name(fqdn, container, ip):
    controller = _controller([], fqdn=fqdn)

    assert controller._to_instances(_pod(ip=ip, container=container)) == []


def test_a_pod_without_status_is_skipped():
    pod = _pod()
    pod.status = None

    assert _controller([])._to_instances(pod) == []


def test_a_pod_with_an_ip_is_still_registered():
    [instance] = _controller([])._to_instances(_pod())

    assert instance["hostname"] == "10-0-0-5.prod.pod.cluster.local"
    assert instance["health"] is True


def test_the_hostname_is_the_raw_ip_without_fqdn():
    [instance] = _controller([], fqdn=False)._to_instances(_pod())

    assert instance["hostname"] == "10.0.0.5"


def test_stale_rows_are_not_used_while_a_pod_waits_for_its_ip():
    # Upgrade: the old pod is gone but its row is still stored; the new pod has no IP yet.
    # Falling back to that row would let wait() accept a dead instance and push the first configuration to it.
    stale = {"hostname": "10-0-0-9.prod.pod.cluster.local", "name": "old", "health": True}
    controller = _controller([_pod(ip=None)], rows=[stale])

    assert controller.get_instances() == []
    controller._api.get_instances.assert_not_called()

    controller._get_controller_instances = lambda: [_pod()]
    assert [instance["hostname"] for instance in controller.get_instances()] == ["10-0-0-5.prod.pod.cluster.local"]


def test_the_pending_mark_does_not_outlive_the_pass_that_set_it():
    controller = _controller([_pod(ip=None)], rows=[{"hostname": "db-bw"}])
    assert controller.get_instances() == []

    controller._get_controller_instances = lambda: []
    assert controller.get_instances() == [{"hostname": "db-bw"}]


def test_the_stored_rows_still_apply_when_there_is_no_pod_at_all():
    controller = _controller([], rows=[{"hostname": "db-bw"}])

    assert controller.get_instances() == [{"hostname": "db-bw"}]

"""A failed Swarm listing must keep the known service ids, so a removal event is not dropped (dev 5e68c4228)."""

import pytest
from test_swarm_controller_gaps import SWARM, _controller_listing, _service_obj


def _tracked(controller, attribute):
    return getattr(controller, f"_SwarmController__{attribute}")


@pytest.mark.parametrize(
    "listing, label, track",
    [
        ("_get_controller_services", "bunkerweb.SERVER_NAME", "swarm_services"),
        ("_get_controller_instances", "bunkerweb.INSTANCE", "swarm_instances"),
    ],
)
def test_a_failed_listing_keeps_the_known_ids(listing, label, track):
    service = _service_obj("web", {label: "x"})
    controller = _controller_listing([service])
    # The id a successful earlier pass recorded.
    setattr(controller, f"_SwarmController__{track}", ["svc-web"])

    controller._SwarmController__client.services.list.side_effect = SWARM.DockerException("daemon down")
    with pytest.raises(SWARM.DockerException):
        getattr(controller, listing)()

    assert _tracked(controller, track) == ["svc-web"]


@pytest.mark.parametrize(
    "listing, track",
    [("_get_controller_services", "swarm_services"), ("_get_controller_instances", "swarm_instances")],
)
def test_a_successful_listing_still_forgets_removed_services(listing, track):
    controller = _controller_listing([])
    setattr(controller, f"_SwarmController__{track}", ["svc-gone"])

    getattr(controller, listing)()

    assert _tracked(controller, track) == []

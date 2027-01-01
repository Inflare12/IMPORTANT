import numpy as np

from .control import Coordinator


class UnusedClient:
    def request(self, *args, **kwargs):
        raise AssertionError("This test must not contact the simulator.")


def test_place_releases_existing_verified_grasp_without_picking_again():
    coordinator = Coordinator(UnusedClient())
    coordinator.object_held = True
    coordinator.last_grasp_position = np.array([-1.0, 0.1, 0.0])
    calls = []

    def place(deadline):
        calls.append(deadline)
        return {"success": True, "reason": "test placement verified"}

    coordinator._place = place
    result = coordinator.run("place")

    assert result["success"] is True
    assert len(calls) == 1
    assert coordinator.object_held is True  # The stub does not simulate release.


def test_place_refuses_when_no_grasp_was_verified():
    coordinator = Coordinator(UnusedClient())

    result = coordinator.run("place")

    assert result["success"] is False
    assert "Pick up the block first" in result["reason"]

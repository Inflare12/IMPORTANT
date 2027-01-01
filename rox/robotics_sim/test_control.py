import numpy as np

from . import control
from .control import Coordinator


class UnusedClient:
    def request(self, *args, **kwargs):
        raise AssertionError("This test must not contact the simulator.")


def test_place_delegates_directly_for_existing_verified_grasp():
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


def test_place_refuses_when_no_grasp_was_verified():
    coordinator = Coordinator(UnusedClient())

    result = coordinator.run("place")

    assert result["success"] is False
    assert "Pick up the block first" in result["reason"]


def test_verified_place_clears_held_object_state(monkeypatch):
    class PlaceClient:
        def request(self, op, **kwargs):
            if op == "ik":
                return {"joints": {"lower_yaw": 0.0}}
            if op == "state":
                return {"contacts": {"lower": []}}
            if op == "verify_place":
                return {"placed": True}
            raise AssertionError(f"Unexpected simulator operation: {op}")

    coordinator = Coordinator(PlaceClient())
    coordinator.object_held = True
    coordinator.last_grasp_position = np.array([-1.0, 0.1, 0.0])
    coordinator._hold = lambda *args, **kwargs: True
    coordinator.vision.visible = lambda: True
    monkeypatch.setattr(control.time, "sleep", lambda *_: None)

    result = coordinator._place(10**9)

    assert result["success"] is True
    assert coordinator.object_held is False
    assert coordinator.last_grasp_position is None


def test_navigation_refuses_to_move_chassis_while_holding_block():
    coordinator = Coordinator(UnusedClient())
    coordinator.object_held = True
    coordinator.last_grasp_position = np.array([-1.0, 0.1, 0.0])

    result = coordinator.run("navigate")

    assert result["success"] is False
    assert "chassis-relative" in result["reason"]



def test_lift_verification_requires_verified_height_and_gripper_contact():
    verify = Coordinator._lift_is_verified

    assert verify(True, {"lifted": True, "height_m": 0.25, "gripper_contact": True})
    assert not verify(False, {"lifted": True, "height_m": 0.25, "gripper_contact": True})
    assert not verify(True, {"lifted": True, "height_m": 0.25, "gripper_contact": False})
    assert not verify(True, {"lifted": False, "height_m": 0.25, "gripper_contact": True})
    assert not verify(True, {"lifted": True, "height_m": float("nan"), "gripper_contact": True})
    assert not verify(True, {"lifted": True, "gripper_contact": True})
    assert not verify(True, None)

def test_detect_prefers_lowest_uncertainty_camera_and_uses_middle_for_ties():
    from types import SimpleNamespace

    coordinator = Coordinator(UnusedClient())
    middle = SimpleNamespace(camera="middle", uncertainty_m=0.09, position=np.zeros(3))
    top = SimpleNamespace(camera="top", uncertainty_m=0.04, position=np.ones(3))
    coordinator.vision.observe_all = lambda: [middle, top]
    coordinator.vision.estimate_depth = lambda detections: None

    assert coordinator.detect() is top

    top.uncertainty_m = middle.uncertainty_m
    assert coordinator.detect() is middle

def test_camera_diagnostics_report_red_block_detections_per_camera():
    from types import SimpleNamespace

    class CameraClient:
        def request(self, operation, **kwargs):
            assert operation == "frame"
            camera = kwargs["camera"]
            return {"camera": camera, "png": "encoded", "width": 640, "height": 480}

    coordinator = Coordinator(CameraClient())
    coordinator.vision.observe = lambda camera: (
        [SimpleNamespace(bbox=(10, 20, 30, 40))] if camera == "top" else []
    )

    result = coordinator.run("cameras")

    assert result["success"] is True
    assert [item["red_block_detections"] for item in result["cameras"]] == [1, 0, 0]
    assert result["cameras"][0]["boxes"] == [[10, 20, 30, 40]]


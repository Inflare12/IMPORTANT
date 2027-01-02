import base64

import cv2
import numpy as np
import pytest

from .control import Coordinator, joint_limits
from .perception import Perception
from .policy import (ACTION_JOINT_ORDER, OBSERVATION_JOINT_ORDER, bounded_target,
                     build_policy_observation, chassis_local_target, incremental_target,
                     verified_pinch)


def test_policy_joint_observation_order_matches_training_agent():
    expected = ["torso"] + [
        f"{arm}_{joint}"
        for arm in ("right", "left", "lower")
        for joint in ("yaw", "shoulder", "elbow", "wrist", "grip1", "grip2")
    ]
    assert OBSERVATION_JOINT_ORDER == expected


def test_policy_action_order_matches_training_agent():
    expected = [
        f"{arm}_{joint}"
        for arm in ("left", "right", "lower")
        for joint in ("yaw", "shoulder", "elbow", "wrist", "grip1", "grip2")
    ]
    assert ACTION_JOINT_ORDER == expected


@pytest.mark.parametrize("action,expected", [(-1.0, 0.065), (0.0, 0.1), (1.0, 0.135)])
def test_deployment_action_is_same_bounded_increment_as_training(action, expected):
    from .control import JointLimit
    assert incremental_target(0.1, action, JointLimit(-1.0, 1.0)) == pytest.approx(expected)


def test_incremental_target_rejects_non_finite_values():
    from .control import JointLimit
    with pytest.raises(ValueError, match="finite"):
        incremental_target(float("nan"), 0.0, JointLimit(-1.0, 1.0))


def test_all_gripper_safety_limits_match_the_simulator_logical_slider_frame():
    limits = joint_limits()
    for arm in ("left", "right", "lower"):
        for finger in (1, 2):
            limit = limits[f"{arm}_grip{finger}"]
            assert limit.minimum == pytest.approx(-0.85)
            assert limit.maximum == pytest.approx(0.65)


def test_float32_actions_stay_inside_joint_limits():
    for limit in joint_limits().values():
        for action in (np.float32(-1), np.float32(0), np.float32(1)):
            value = bounded_target(limit, action)
            assert limit.minimum <= value <= limit.maximum


def test_world_target_is_transformed_into_rotated_chassis_frame():
    # Chassis local +X points along world +Z after a quarter-turn.
    basis_columns = np.asarray([[0, 0, 1], [0, 1, 0], [-1, 0, 0]], dtype=float)
    world_target = np.asarray([0, 0, -2], dtype=float)
    local = chassis_local_target(world_target, [0, 0, 0], basis_columns)
    assert np.allclose(local, [2, 0, 0])


def test_chassis_local_target_rejects_invalid_basis():
    with pytest.raises(ValueError):
        chassis_local_target([1, 0, 0], [0, 0, 0], np.zeros((3, 3)))



def test_assistant_control_has_no_legacy_scripted_motion_helpers():
    assert not hasattr(Coordinator, "_hold")
    assert not hasattr(Coordinator, "_pick")
    assert not hasattr(Coordinator, "_place")


@pytest.mark.parametrize("task", ["navigate", "pick", "place"])
def test_assistant_executor_fails_closed_for_scripted_tasks(task):
    class Client:
        def __init__(self):
            self.calls = []

        def request(self, operation, **kwargs):
            self.calls.append((operation, kwargs))
            raise AssertionError("A disabled scripted task must not contact the simulator.")

    client = Client()
    coordinator = Coordinator(client, execute=False)
    result = coordinator.run(task)
    assert result["success"] is False
    assert "scripted, not learned" in result["reason"]
    assert client.calls == []



def test_grasp_success_requires_both_finger_contacts():
    assert verified_pinch({"finger_contacts": {"lower": [["RedBlock"], ["RedBlock"]]}})


@pytest.mark.parametrize("contacts", [
    [[], ["RedBlock"]],
    [["RedBlock"], []],
    [["RedBlock"]],
    [["RedBlock"], ["OtherObject"]],
    [],
])
def test_grasp_rejects_one_sided_or_missing_contact(contacts):
    assert not verified_pinch({"finger_contacts": {"lower": contacts}})



def _valid_policy_state():
    return {
        "effectors": {"lower": [0.5, 0.2, -0.3]},
        "joints": {key: 0.0 for key in OBSERVATION_JOINT_ORDER},
    }


def test_deployment_observation_matches_training_shape_and_order():
    obs = build_policy_observation(_valid_policy_state())
    assert obs.shape == (22,)
    assert obs.dtype == np.float32
    assert np.allclose(obs[:3], [0.25, 0.2 / 3, -0.15])


def test_deployment_observation_clips_values_to_training_bounds():
    state = _valid_policy_state()
    state["effectors"]["lower"] = [100, -100, 100]
    obs = build_policy_observation(state)
    assert np.all(obs[:3] == np.asarray([1, -1, 1], dtype=np.float32))


def test_deployment_observation_rejects_non_finite_joint_state():
    state = _valid_policy_state()
    state["joints"]["right_yaw"] = float("nan")
    with pytest.raises(ValueError, match="right_yaw"):
        build_policy_observation(state)


def test_policy_camera_observations_are_rgb_uint8_tensors():
    class CameraClient:
        def request(self, operation, camera):
            assert operation == "frame"
            image = np.zeros((480, 640, 3), dtype=np.uint8)
            image[:, :, {"top": 0, "middle": 1, "lower": 2}[camera]] = 255
            ok, encoded = cv2.imencode(".png", image)
            assert ok
            return {"camera": camera, "png": base64.b64encode(encoded).decode("ascii")}

    observations = Perception(CameraClient()).policy_observation()
    assert set(observations) == {"top_vision2d", "middle_vision2d", "lower_vision2d"}
    for frame in observations.values():
        assert frame.shape == (64, 64, 3)
        assert frame.dtype == np.uint8

import numpy as np

from .control import joint_limits
from .policy import bounded_target


def test_float32_actions_stay_inside_joint_limits():
    for limit in joint_limits().values():
        for action in (np.float32(-1), np.float32(0), np.float32(1)):
            value = bounded_target(limit, action)
            assert limit.minimum <= value <= limit.maximum



def test_policy_observation_has_training_order_and_expected_shape():
    from .policy import POLICY_JOINT_ORDER, build_observation

    expected = (
        "torso",
        "right_yaw", "right_shoulder", "right_elbow", "right_wrist", "right_grip1", "right_grip2",
        "left_yaw", "left_shoulder", "left_elbow", "left_wrist", "left_grip1", "left_grip2",
        "lower_yaw", "lower_shoulder", "lower_elbow", "lower_wrist", "lower_grip1", "lower_grip2",
    )
    assert POLICY_JOINT_ORDER == expected
    joints = {key: 0.0 for key in expected}
    obs = build_observation([1, 2, 3], [0.5, 1, -0.5], joints)
    assert obs.shape == (25,)
    assert obs.dtype == np.float32
    assert np.isfinite(obs).all()


def test_policy_observation_rejects_non_finite_values():
    import pytest
    from .policy import build_observation

    from .policy import POLICY_JOINT_ORDER
    joints = {key: 0.0 for key in POLICY_JOINT_ORDER}
    joints["lower_elbow"] = float("nan")
    with pytest.raises(ValueError, match="non-finite"):
        build_observation([0, 0, 0], [0, 0, 0], joints)


def test_python_policy_joint_order_matches_godot_training_order():
    import re
    from pathlib import Path
    from .policy import POLICY_JOINT_ORDER

    source = Path(__file__).with_name("agent.gd").read_text(encoding="utf-8")
    block = source.split("const POLICY_JOINT_ORDER := [", 1)[1].split("]", 1)[0]
    godot_order = tuple(re.findall(r'"([a-z0-9_]+)"', block))
    assert godot_order == POLICY_JOINT_ORDER



def test_policy_contract_rejects_place_until_goal_features_are_deployed():
    import pytest
    from .policy import validate_policy_contract

    with pytest.raises(ValueError, match="29-value goal-aware observation"):
        validate_policy_contract("place", (29,), (20,))


def test_policy_contract_rejects_incompatible_checkpoint_shapes():
    import pytest
    from .policy import validate_policy_contract

    with pytest.raises(ValueError, match="25-value deployment contract"):
        validate_policy_contract("reach", (29,), (20,))
    with pytest.raises(ValueError, match="20-value deployment contract"):
        validate_policy_contract("reach", (25,), (18,))


def test_policy_contract_accepts_supported_checkpoint_shapes():
    from .policy import validate_policy_contract

    validate_policy_contract("reach", (25,), (20,))


def test_policy_target_is_converted_from_world_to_chassis_frame():
    from .policy import target_in_chassis_frame

    class FakeClient:
        def __init__(self):
            self.requested = None

        def request(self, op, **fields):
            self.requested = (op, fields)
            return {"position": [0.25, 0.5, -0.75]}

    client = FakeClient()
    local = target_in_chassis_frame(client, [4.0, 1.0, -2.0])
    assert client.requested == (
        "world_to_chassis",
        {"position": [4.0, 1.0, -2.0]},
    )
    np.testing.assert_allclose(local, [0.25, 0.5, -0.75])


def test_policy_target_rejects_invalid_frame_conversion():
    import pytest
    from .policy import target_in_chassis_frame

    class InvalidClient:
        def request(self, op, **fields):
            return {"position": [0.0, float("nan"), 0.0]}

    with pytest.raises(ValueError, match="invalid chassis-frame"):
        target_in_chassis_frame(InvalidClient(), [1.0, 2.0, 3.0])

def test_capsule_joint_allows_full_turn_rotation_without_hinge_limit():
    from pathlib import Path

    source = Path(__file__).with_name("robot.gd").read_text(encoding="utf-8")
    assert 'connect_joint("torso", chassis, torso, Vector3(0,0.5,0), Vector3.UP, -PI, PI, false, false)' in source
    assert "use_limit and not wheel" in source
    assert 'const MODEL = preload("res://Robot/rox.tscn")' in source

def test_lower_arm_mount_is_on_capsule_above_storage_and_keeps_source_scene():
    from pathlib import Path

    robot_source = Path(__file__).with_name("robot.gd").read_text(encoding="utf-8")
    scene_source = Path(__file__).parents[1] / "Robot" / "rox.tscn"
    scene_text = scene_source.read_text(encoding="utf-8")

    assert "const LOWER_ARM_MOUNT_ROOT := Vector3(-0.53,0.70,-0.20)" in robot_source
    assert "make_arm(\"lower\", torso," in robot_source
    assert "LOWER_ARM_MOUNT_ROOT, 0.4)" in robot_source
    assert "torso.to_local(global_transform * LOWER_ARM_MOUNT_ROOT)" not in robot_source
    assert 'attach(torso, "Robot/Chasis/LowerArmBase/MeshInstance3D")' in robot_source
    assert 'make_arm("lower", torso,' in robot_source
    assert "var yaw_limit := PI if id == \"lower\" else 0.7" in robot_source
    assert 'parent="Robot/Chasis/LowerArmBase/UpperArm"' in scene_text
    assert 'name="LowerArmBase"' in scene_text



def test_policy_deployment_requires_training_metadata(tmp_path):
    import pytest
    from .policy import run_policy

    checkpoint = tmp_path / "grasp.zip"
    checkpoint.touch()
    with pytest.raises(ValueError, match="missing run_config.json"):
        run_policy(None, checkpoint, "grasp")


def test_policy_deployment_rejects_task_metadata_mismatch(tmp_path):
    import json
    import pytest
    from .policy import run_policy

    checkpoint = tmp_path / "grasp.zip"
    checkpoint.touch()
    (tmp_path / "run_config.json").write_text(
        json.dumps({"task": "reach", "focused": True}), encoding="utf-8"
    )
    with pytest.raises(ValueError, match="task metadata"):
        run_policy(None, checkpoint, "grasp")

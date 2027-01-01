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
    assert obs.shape == (24,)
    assert obs.dtype == np.float32
    assert np.isfinite(obs).all()


def test_policy_observation_rejects_non_finite_values():
    import pytest
    from .policy import build_observation

    joints = {key: 0.0 for key in __import__(
        "rox.robotics_sim.policy", fromlist=["POLICY_JOINT_ORDER"]).POLICY_JOINT_ORDER}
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

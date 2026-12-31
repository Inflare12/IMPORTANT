import math

from rox.robotics.state_verification import motion_confirmed


def state():
    return {"base_position": [0.0, 0.0, 0.0], "base_yaw": 0.0,
            "joint_angles": [0.0] * 15}


def action(index):
    values = [0.0] * 18
    values[index] = 0.5
    return values


def test_confirms_base_x_and_z_motion():
    before = state()
    after = state()
    after["base_position"] = [0.1, 0.0, -0.2]
    assert motion_confirmed(before, after, action(0))
    assert motion_confirmed(before, after, action(1))


def test_confirms_base_yaw_across_angle_wrap():
    before = state()
    after = state()
    before["base_yaw"] = math.pi - 0.01
    after["base_yaw"] = -math.pi + 0.01
    assert motion_confirmed(before, after, action(2))


def test_confirms_turret_and_arm_joint_motion():
    before = state()
    after = state()
    after["joint_angles"][0] = 0.2
    assert motion_confirmed(before, after, action(3))
    after["joint_angles"][0] = 0.0
    after["joint_angles"][5] = -0.3
    assert motion_confirmed(before, after, action(8))


def test_fails_closed_for_missing_or_unchanged_state():
    before = state()
    assert not motion_confirmed(before, state(), action(0))
    assert not motion_confirmed({}, {}, action(0))
    assert not motion_confirmed(before, state(), [0.0] * 18)


def test_rejects_multi_axis_and_invalid_action_shapes():
    before = state()
    after = state()
    after["base_position"][0] = 1.0
    multi = action(0)
    multi[1] = 1.0
    assert not motion_confirmed(before, after, multi)
    assert not motion_confirmed(before, after, [1.0, 0.0])


def test_rejects_non_finite_or_non_numeric_actions():
    before = state()
    after = state()
    after["base_position"][0] = 1.0
    non_finite = action(0)
    non_finite[1] = float("nan")
    non_numeric = action(0)
    non_numeric[1] = "not-a-number"
    assert not motion_confirmed(before, after, non_finite)
    assert not motion_confirmed(before, after, non_numeric)

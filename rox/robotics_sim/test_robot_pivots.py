from pathlib import Path


def test_robot_physics_uses_authored_pivot_frames_and_axes():
    root = Path(__file__).resolve().parents[2]
    scene = (root / "rox" / "Robot" / "rox.tscn").read_text(encoding="utf-8")
    robot = (root / "rox" / "robotics_sim" / "robot.gd").read_text(encoding="utf-8")

    for node_name in (
        "Axel1Pivot", "Axel2Pivot", "TorsoPivot", "LowerArmBasePivot",
        "RightArmBasePivot", "LeftArmBasePivot", "UpperArmPivot",
        "LowerArmPivot", "GripperPivot", "FingerPivot1", "FingerPivot2",
    ):
        assert f'name="{node_name}"' in scene

    for arm_root in (
        "RightArmBasePivot/RightArmBase/UpperArmPivot/UpperArm",
        "LeftArmBasePivot/LeftArmBase/UpperArmPivot/UpperArm",
        "LowerArmBasePivot/LowerArmBase/UpperArmPivot/UpperArm",
    ):
        assert arm_root in robot

    assert "yaw_pose.basis.y.normalized()" in robot
    assert "shoulder_pose.basis.z.normalized()" in robot
    assert "elbow_pose.basis.z.normalized()" in robot
    assert "wrist_pose.basis.z.normalized()" in robot
    assert "wheel_pose.basis.y.normalized()" in robot
    assert "(finger2_pos - finger1_pos).normalized()" in robot
    # The three authored gripper branches use different finger-pivot names/parents.
    assert 'wrist_pivot_path + "/Gripper/FingerPivot1"' in robot
    assert 'wrist_pivot_path + "/FingerPivot1"' in robot
    assert 'wrist_pivot_path + "/Gripper/Finger1Pivot"' in robot
    assert 'wrist_pivot_path + "/Gripper/Finger2Pivot"' in robot
    assert 'wrist_pivot_path + "/Gripper/Camera/camera_shape"' in robot
    assert "mesh_x_end(upper_mesh_path" not in robot
    assert "mesh_x_end(fore_mesh_path" not in robot
    assert "elbow: Vector3 = elbow_pose.origin" in robot
    assert "wrist_pos: Vector3 = wrist_pose.origin" in robot


def test_analytic_ik_fails_closed_for_unexpected_pivot_axes():
    root = Path(__file__).resolve().parents[2]
    robot = (root / "rox" / "robotics_sim" / "robot.gd").read_text(encoding="utf-8")
    assert "arm_lengths[arm].shoulder_axis.dot(Vector3.BACK) < 0.98" in robot
    assert "arm_lengths[arm].elbow_axis.dot(Vector3.BACK) < 0.98" in robot
    assert "arm_lengths[arm].wrist_axis.dot(Vector3.BACK) < 0.98" in robot

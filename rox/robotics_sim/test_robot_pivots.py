import re
from pathlib import Path


def _scene_node_paths(scene_text):
    paths = set()
    for line in scene_text.splitlines():
        match = re.match(r'^\[node name="([^"]+)" type="[^"]+" parent="([^"]+)"', line)
        if match:
            name, parent = match.groups()
            paths.add(name if parent == "." else parent + "/" + name)
    return paths


def test_robot_physics_uses_authored_pivot_frames_and_axes():
    root = Path(__file__).resolve().parents[2]
    scene = (root / "rox" / "Robot" / "rox.tscn").read_text(encoding="utf-8")
    robot = (root / "rox" / "robotics_sim" / "robot.gd").read_text(encoding="utf-8")
    nodes = _scene_node_paths(scene)

    arm_bases = {
        "right": "Robot/Chasis/TorsoPivot/Torso/HeadPivot/Head/RightArmBasePivot/RightArmBase",
        "left": "Robot/Chasis/TorsoPivot/Torso/HeadPivot/Head/LeftArmBasePivot/LeftArmBase",
        "lower": "Robot/Chasis/LowerArmBasePivot/LowerArmBase",
    }
    for arm, base in arm_bases.items():
        upper = base + "/UpperArmPivot/UpperArm"
        elbow = upper + "/LowerArmPivot"
        forearm = elbow + "/LowerArm"
        wrist = forearm + "/GripperPivot"
        assert base in nodes
        assert base + "/UpperArmPivot" in nodes
        assert upper in nodes
        assert elbow in nodes
        assert forearm in nodes
        assert wrist in nodes
        assert wrist + "/Gripper" in nodes
        assert base + "/MeshInstance3D" in nodes
        assert upper + "/MeshInstance3D" in nodes
        assert forearm + "/MeshInstance3D2" in nodes
        assert wrist + "/Gripper/MeshInstance3D" in nodes

        if arm == "left":
            finger1 = wrist + "/FingerPivot1"
            finger2 = wrist + "/FingerPivot2"
        elif arm == "lower":
            finger1 = wrist + "/Gripper/Finger1Pivot"
            finger2 = wrist + "/Gripper/Finger2Pivot"
        else:
            finger1 = wrist + "/Gripper/FingerPivot1"
            finger2 = wrist + "/Gripper/FingerPivot2"
        assert finger1 in nodes
        assert finger2 in nodes
        assert finger1 + "/Finger1/MeshInstance3D" in nodes
        assert finger2 + "/Finger2/MeshInstance3D" in nodes

    for wheel in (
        "Robot/Chasis/Axel1Pivot/Axel1/WheelFL/Wheel",
        "Robot/Chasis/Axel1Pivot/Axel1/WheelFR/Wheel",
        "Robot/Chasis/Axel2Pivot/Axel2/WheelBL/Wheel",
        "Robot/Chasis/Axel2Pivot/Axel2/WheelBR/Wheel",
    ):
        assert wheel in nodes

    lower_camera = (
        arm_bases["lower"] + "/UpperArmPivot/UpperArm/LowerArmPivot/LowerArm/"
        "GripperPivot/Gripper/Camera/camera_shape"
    )
    assert lower_camera in nodes

    for source in (
        "yaw_pose.basis.y.normalized()",
        "shoulder_pose.basis.z.normalized()",
        "elbow_pose.basis.z.normalized()",
        "wrist_pose.basis.z.normalized()",
        "wheel_pose.basis.y.normalized()",
        "(finger2_pos - finger1_pos).normalized()",
        'wrist_pivot_path + "/FingerPivot1"',
        'wrist_pivot_path + "/Gripper/Finger1Pivot"',
        "attach(yaw, base_mesh_path, true)",
        'connect_joint(id + "_yaw", parent, yaw, yaw_origin',
        'connect_joint(id + "_shoulder", yaw, upper, pivot',
        "base_to_shoulder",
    ):
        assert source in robot

    assert "mesh_x_end(upper_mesh_path" not in robot
    assert "mesh_x_end(fore_mesh_path" not in robot
    assert "elbow: Vector3 = elbow_pose.origin" in robot
    assert "wrist_pos: Vector3 = wrist_pose.origin" in robot


def test_analytic_ik_fails_closed_for_unexpected_pivot_axes_and_solves_offset():
    root = Path(__file__).resolve().parents[2]
    robot = (root / "rox" / "robotics_sim" / "robot.gd").read_text(encoding="utf-8")
    assert "arm_lengths[arm].yaw_axis.dot(Vector3.UP) < 0.98" in robot
    assert "arm_lengths[arm].shoulder_axis.dot(Vector3.BACK) < 0.98" in robot
    assert "arm_lengths[arm].elbow_axis.dot(Vector3.BACK) < 0.98" in robot
    assert "arm_lengths[arm].wrist_axis.dot(Vector3.BACK) < 0.98" in robot
    assert "var fixed_offset: Vector3 = arm_lengths[arm].base_to_shoulder + arm_lengths[arm].tip_offset" in robot
    assert "var derivative: float = (next_rotated.z - rotated.z) / epsilon" in robot
    assert "upper_rest_angle" in robot
    assert "fore_rest_angle" in robot

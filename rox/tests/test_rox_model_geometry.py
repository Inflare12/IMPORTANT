from pathlib import Path


MODEL = Path(__file__).resolve().parents[1] / "Training" / "rox_model.gd"


def test_upper_shell_meets_turntable_without_original_float_gap():
    source = MODEL.read_text(encoding="utf-8")
    assert "turret.position.y = 0.48" in source
    assert "Vector3(0, -0.08, 0)" in source
    assert "capsule.position.y = 0.525" in source
    # Capsule bottom and turntable top are both turret-local y=0.
    assert "RotatingTurntable" in source


def test_head_camera_is_real_and_wheel_axes_are_corrected():
    source = MODEL.read_text(encoding="utf-8")
    assert 'head_camera.name = "HeadCamera3D"' in source
    assert "wheel.rotation.z = PI / 2.0" in source
    assert "wheel.rotation.x = PI / 2.0" not in source


def test_three_arm_mounts_and_wrist_cameras_remain_present():
    source = MODEL.read_text(encoding="utf-8")
    for node_name in ('"UpperArmLeft"', '"UpperArmRight"', '"FloorArm"', '"WristCamera"'):
        assert node_name in source

def test_wheels_meet_training_floor_without_visible_vertical_gap():
    source = MODEL.read_text(encoding="utf-8")
    assert 'floor_mesh.size = Vector3(30.0, 0.1, 30.0)' in (MODEL.parent / "rox_training.gd").read_text(encoding="utf-8")
    assert 'floor_box.size = Vector3(30.0, 0.1, 30.0)' in (MODEL.parent / "rox_training.gd").read_text(encoding="utf-8")
    assert 'floor.position.y = -0.08' in (MODEL.parent / "rox_training.gd").read_text(encoding="utf-8")
    assert 'wheel_mesh.top_radius = 0.14' in source
    assert 'wheel.position = Vector3(x, 0.11, z)' in source

import os
from pathlib import Path

import pytest

from rox.robotics.godot_env import GodotReachEnv
from rox.robotics.sensors import LaserScan


def test_python_lidar_adapter_validates_physics_scan_contract():
    env = object.__new__(GodotReachEnv)
    env._request = lambda method, params=None: {
        "source": "godot_physics_raycasts",
        "ranges_m": [6.0, 1.25, 0.0, 2.5],
        "angle_min_rad": -3.141592653589793,
        "angle_increment_rad": 1.5707963267948966,
        "range_min_m": 0.12,
        "range_max_m": 6.0,
        "ray_count": 4,
        "hit_count": 2,
    }
    scan = env.lidar_scan()
    assert isinstance(scan, LaserScan)
    assert scan.ranges_m == (6.0, 1.25, 0.0, 2.5)
    assert scan.nearest_obstacle_m() == 1.25
    assert scan.obstacle_detected(1.5)


def test_python_lidar_adapter_rejects_unidentified_or_malformed_sensor_data():
    env = object.__new__(GodotReachEnv)
    env._request = lambda method, params=None: {"source": "simulator_ground_truth", "ranges_m": [1.0]}
    with pytest.raises(RuntimeError, match="physics raycasts"):
        env.lidar_scan()
    env._request = lambda method, params=None: {
        "source": "godot_physics_raycasts",
        "ranges_m": [float("nan")],
        "angle_min_rad": 0.0,
        "angle_increment_rad": 1.0,
        "range_min_m": 0.1,
        "range_max_m": 5.0,
        "ray_count": 1,
    }
    with pytest.raises(ValueError):
        env.lidar_scan()


def test_live_godot_lidar_uses_physics_raycasts():
    binary = os.environ.get("ROX_GODOT_BIN")
    if not binary:
        pytest.skip("Godot executable is not configured.")
    project = Path(__file__).resolve().parents[1] / "Training"
    env = GodotReachEnv(project, godot_binary=binary, port=5141)
    try:
        env.reset(seed=19)
        scan = env.lidar_scan()
        assert len(scan.ranges_m) == 181
        assert scan.angle_min_rad == pytest.approx(-3.141592653589793)
        assert scan.angle_increment_rad == pytest.approx(2 * 3.141592653589793 / 180)
        assert all(0.0 <= value <= scan.range_max_m for value in scan.ranges_m)
        # The north obstacle is a real StaticBody3D with a BoxShape3D in Godot.
        assert scan.nearest_obstacle_m() is not None
        assert scan.nearest_obstacle_m() < 2.0
    finally:
        env.close()

import pytest

from rox.robotics.sensors import BatterySample, CameraFrameStatus, ImuSample, LaserScan


def test_lidar_scan_filters_invalid_returns_and_detects_obstacle():
    scan = LaserScan.create(
        [0.0, 0.12, 0.8, 4.0, 9.0],
        angle_min_rad=-1.0,
        angle_increment_rad=0.5,
        range_min_m=0.1,
        range_max_m=5.0,
    )
    assert scan.valid_ranges_m == (0.12, 0.8, 4.0)
    assert scan.nearest_obstacle_m() == 0.12
    assert scan.obstacle_detected(0.2)
    assert not scan.obstacle_detected(0.1)


def test_lidar_rejects_non_finite_and_invalid_geometry():
    with pytest.raises(ValueError):
        LaserScan.create([float("nan")], angle_min_rad=0, angle_increment_rad=1,
                         range_min_m=0.1, range_max_m=5)
    with pytest.raises(ValueError):
        LaserScan.create([1], angle_min_rad=0, angle_increment_rad=0,
                         range_min_m=0.1, range_max_m=5)


def test_battery_imu_and_camera_contracts_validate_samples():
    BatterySample(12.0, 0.3, 75.0, 1.0)
    ImuSample((0.0, 0.0, 9.8), (0.0, 0.0, 0.1), 1.0)
    CameraFrameStatus(640, 480, 30.0, 1.0)
    with pytest.raises(ValueError):
        BatterySample(12.0, 0.3, 120.0, 1.0)
    with pytest.raises(ValueError):
        ImuSample((0.0, 0.0), (0.0, 0.0, 0.1), 1.0)
    with pytest.raises(ValueError):
        CameraFrameStatus(0, 480, 30.0, 1.0)

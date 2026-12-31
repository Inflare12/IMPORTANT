from types import SimpleNamespace

import pytest

from rox.robotics.contracts import RobotCommand
from rox.robotics.ros2_adapter import (
    Ros2LaserScanSource,
    Ros2TwistCommandSink,
    laser_scan_from_ros2,
)


def message(ranges=(1.0, float("inf"), 2.0)):
    return SimpleNamespace(
        ranges=list(ranges),
        angle_min=-1.0,
        angle_increment=0.5,
        range_min=0.1,
        range_max=8.0,
    )


def test_ros2_laser_scan_conversion_maps_infinity_to_max_range():
    scan = laser_scan_from_ros2(message())
    assert scan.ranges_m == (1.0, 8.0, 2.0)
    assert scan.sequence == 0


def test_ros2_lidar_source_increments_sequence_and_rejects_stale_data():
    now = [10.0]
    source = Ros2LaserScanSource(max_age_s=0.5, clock=lambda: now[0])
    first = source.update_message(message())
    second = source.update_message(message((1.5, 2.5)))
    assert first.sequence == 1
    assert second.sequence == 2
    assert source.read_scan() == second
    now[0] += 0.6
    with pytest.raises(RuntimeError, match="stale"):
        source.read_scan()


def test_ros2_lidar_source_invalidates_cache_on_clock_reversal():
    now = [5.0]
    source = Ros2LaserScanSource(clock=lambda: now[0])
    source.update_message(message())
    now[0] = 4.0
    with pytest.raises(RuntimeError, match="clock fault"):
        source.read_scan()
    now[0] = 6.0
    with pytest.raises(RuntimeError, match="No ROS 2"):
        source.read_scan()


def test_ros2_scan_rejects_nan_and_negative_ranges():
    with pytest.raises(ValueError, match="invalid range"):
        laser_scan_from_ros2(message((float("nan"),)))
    with pytest.raises(ValueError, match="invalid range"):
        laser_scan_from_ros2(message((-0.1,)))


class Publisher:
    def __init__(self):
        self.messages = []
    def publish(self, message):
        self.messages.append(message)


def twist():
    return SimpleNamespace(
        linear=SimpleNamespace(x=0.0, y=0.0, z=0.0),
        angular=SimpleNamespace(x=0.0, y=0.0, z=0.0),
    )


def test_ros2_twist_sink_publishes_bounded_deadman_base_commands():
    publisher = Publisher()
    sink = Ros2TwistCommandSink(publisher, twist)
    result = sink.send(RobotCommand(
        base={"linear_x_m_s": 0.1, "angular_z_rad_s": -0.2},
        deadman=True,
    ))
    assert result["accepted"] is True
    assert publisher.messages[-1].linear.x == pytest.approx(0.1)
    assert publisher.messages[-1].angular.z == pytest.approx(-0.2)
    sink.stop()
    assert publisher.messages[-1].linear.x == 0.0
    assert publisher.messages[-1].angular.z == 0.0


def test_ros2_twist_sink_rejects_commands_without_deadman_or_outside_limits():
    sink = Ros2TwistCommandSink(Publisher(), twist)
    with pytest.raises(PermissionError, match="deadman"):
        sink.send(RobotCommand(base={"linear_x_m_s": 0.1}))
    with pytest.raises(ValueError, match="limits"):
        sink.send(RobotCommand(base={"linear_x_m_s": 0.2}, deadman=True))
    with pytest.raises(ValueError, match="base velocity only"):
        sink.send(RobotCommand(joints={"shoulder": 0.1}, deadman=True))
    with pytest.raises(ValueError, match="Unsupported ROS 2 base"):
        sink.send(RobotCommand(base={"forward": 0.1}, deadman=True))

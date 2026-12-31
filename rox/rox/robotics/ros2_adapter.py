"""Optional ROS 2 sensor/velocity adapters; importing this module needs no ROS install."""
from __future__ import annotations

from math import isfinite
from threading import RLock
from time import monotonic
from typing import Any, Callable

from rox.robotics.contracts import RobotCommand
from rox.robotics.sensors import LaserScan


def laser_scan_from_ros2(message: Any, *, sequence: int = 0) -> LaserScan:
    """Convert sensor_msgs/LaserScan into ROX units, treating +inf as no return."""
    try:
        range_min = float(message.range_min)
        range_max = float(message.range_max)
        raw_ranges = tuple(float(value) for value in message.ranges)
        angle_min = float(message.angle_min)
        angle_increment = float(message.angle_increment)
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValueError("Malformed ROS 2 LaserScan message.") from exc
    if not raw_ranges:
        raise ValueError("ROS 2 LaserScan contains no range samples.")
    converted: list[float] = []
    for value in raw_ranges:
        if value != value or value == float("-inf") or value < 0:
            raise ValueError("ROS 2 LaserScan contains an invalid range sample.")
        converted.append(range_max if value == float("inf") else min(value, range_max))
    return LaserScan.create(
        converted,
        angle_min_rad=angle_min,
        angle_increment_rad=angle_increment,
        range_min_m=range_min,
        range_max_m=range_max,
        sequence=sequence,
    )


class Ros2LaserScanSource:
    """Thread-safe, freshness-checked source fed by a ROS 2 subscription callback."""

    def __init__(
        self,
        *,
        max_age_s: float = 0.5,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        if isinstance(max_age_s, bool) or not isinstance(max_age_s, (int, float)) or not isfinite(max_age_s) or max_age_s <= 0:
            raise ValueError("LiDAR maximum age must be finite and positive.")
        if not callable(clock):
            raise TypeError("LiDAR clock must be callable.")
        self.max_age_s = float(max_age_s)
        self._clock = clock
        self._lock = RLock()
        self._scan: LaserScan | None = None
        self._received_at: float | None = None
        self._sequence = 0

    def update_message(self, message: Any) -> LaserScan:
        scan = laser_scan_from_ros2(message, sequence=self._sequence + 1)
        now = self._clock()
        if not isfinite(now) or now < 0:
            raise RuntimeError("LiDAR receive clock is invalid.")
        with self._lock:
            if self._received_at is not None and now < self._received_at:
                self._scan = None
                self._received_at = None
                raise RuntimeError("LiDAR receive clock moved backwards.")
            self._sequence += 1
            self._scan = LaserScan(
                scan.ranges_m, scan.angle_min_rad, scan.angle_increment_rad,
                scan.range_min_m, scan.range_max_m, self._sequence,
            )
            self._received_at = now
            return self._scan

    def read_scan(self) -> LaserScan:
        with self._lock:
            if self._scan is None or self._received_at is None:
                raise RuntimeError("No ROS 2 LiDAR scan has been received.")
            now = self._clock()
            if not isfinite(now) or now < self._received_at:
                self._scan = None
                self._received_at = None
                raise RuntimeError("LiDAR clock fault; cached scan invalidated.")
            if now - self._received_at > self.max_age_s:
                self._scan = None
                self._received_at = None
                raise RuntimeError("ROS 2 LiDAR scan is stale.")
            return self._scan


def create_ros2_lidar_node(
    *,
    topic: str = "/scan",
    node_name: str = "rox_lidar_bridge",
    max_age_s: float = 0.5,
) -> tuple[Any, Ros2LaserScanSource]:
    """Create an optional rclpy subscription node and its validated scan source."""
    if not isinstance(topic, str) or not topic.startswith("/"):
        raise ValueError("ROS 2 LiDAR topic must be an absolute topic name.")
    try:
        from rclpy.node import Node
        from sensor_msgs.msg import LaserScan as RosLaserScan
    except ImportError as exc:
        raise RuntimeError("ROS 2 Python packages rclpy and sensor_msgs are required.") from exc
    source = Ros2LaserScanSource(max_age_s=max_age_s)

    class _LidarNode(Node):
        def __init__(self) -> None:
            super().__init__(node_name)
            self._subscription = self.create_subscription(
                RosLaserScan, topic, self._on_scan, 10
            )

        def _on_scan(self, message: Any) -> None:
            try:
                source.update_message(message)
            except (ValueError, RuntimeError) as exc:
                self.get_logger().warning(f"Rejected LiDAR scan: {exc}")

    return _LidarNode(), source


class Ros2TwistCommandSink:
    """Base-only ROS 2 velocity publisher; place behind RobotController/SafetySupervisor.

    The adapter intentionally rejects joint commands and requires a deadman flag.
    It does not implement an arm driver, hardware E-stop, or certified safety layer.
    """

    def __init__(
        self,
        publisher: Any,
        twist_factory: Callable[[], Any],
        *,
        max_linear_speed_m_s: float = 0.15,
        max_angular_speed_rad_s: float = 0.5,
    ) -> None:
        for value in (max_linear_speed_m_s, max_angular_speed_rad_s):
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value) or value <= 0:
                raise ValueError("ROS 2 velocity limits must be finite and positive.")
        if not callable(twist_factory):
            raise TypeError("A ROS 2 Twist factory is required.")
        self.publisher = publisher
        self.twist_factory = twist_factory
        self.max_linear_speed_m_s = float(max_linear_speed_m_s)
        self.max_angular_speed_rad_s = float(max_angular_speed_rad_s)

    def send(self, command: RobotCommand) -> dict[str, Any]:
        if command.joints:
            raise ValueError("ROS 2 Twist adapter supports base velocity only.")
        if command.deadman is not True:
            raise PermissionError("ROS 2 base command requires an active deadman.")
        unsupported = set(command.base) - {"linear_x_m_s", "angular_z_rad_s"}
        if unsupported:
            raise ValueError(f"Unsupported ROS 2 base command fields: {sorted(unsupported)}")
        linear = command.base.get("linear_x_m_s", 0.0)
        angular = command.base.get("angular_z_rad_s", 0.0)
        if any(isinstance(v, bool) or not isinstance(v, (int, float)) or not isfinite(v) for v in (linear, angular)):
            raise ValueError("ROS 2 velocity commands must be finite numbers.")
        if abs(linear) > self.max_linear_speed_m_s or abs(angular) > self.max_angular_speed_rad_s:
            raise ValueError("ROS 2 velocity command exceeds configured software limits.")
        message = self.twist_factory()
        message.linear.x = float(linear)
        message.angular.z = float(angular)
        self.publisher.publish(message)
        return {"accepted": True, "linear_x_m_s": float(linear), "angular_z_rad_s": float(angular)}

    def stop(self) -> None:
        message = self.twist_factory()
        message.linear.x = 0.0
        message.angular.z = 0.0
        self.publisher.publish(message)


def ros2_image_to_array(message: Any) -> Any:
    """Decode common uncompressed ROS 2 Image encodings without cv_bridge."""
    try:
        import numpy as np
    except ImportError as exc:
        raise RuntimeError("NumPy is required for ROS 2 camera frames.") from exc
    try:
        height = int(message.height)
        width = int(message.width)
        step = int(message.step)
        encoding = str(message.encoding).lower()
        raw = message.data
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValueError("Malformed ROS 2 Image message.") from exc
    channels_by_encoding = {
        "mono8": 1, "8uc1": 1,
        "rgb8": 3, "bgr8": 3, "8uc3": 3,
        "rgba8": 4, "bgra8": 4, "8uc4": 4,
    }
    channels = channels_by_encoding.get(encoding)
    if height <= 0 or width <= 0 or channels is None:
        raise ValueError(f"Unsupported ROS 2 image dimensions or encoding: {encoding}")
    row_bytes = width * channels
    if step < row_bytes:
        raise ValueError("ROS 2 Image row stride is invalid.")
    try:
        raw_view = memoryview(raw)
    except TypeError as exc:
        raise ValueError("ROS 2 Image data does not expose a byte buffer.") from exc
    if raw_view.nbytes < height * step:
        raise ValueError("ROS 2 Image data is shorter than its declared dimensions.")
    rows = np.frombuffer(raw_view, dtype=np.uint8, count=height * step).reshape(height, step)
    pixels = rows[:, :row_bytes].reshape(height, width, channels).copy()
    return pixels[:, :, 0] if channels == 1 else pixels


class Ros2ImageFrameSource:
    """Freshness-checked camera frames fed by a ROS 2 Image subscription."""

    def __init__(
        self,
        *,
        max_age_s: float = 0.5,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        if isinstance(max_age_s, bool) or not isinstance(max_age_s, (int, float)) or not isfinite(max_age_s) or max_age_s <= 0:
            raise ValueError("Camera maximum age must be finite and positive.")
        if not callable(clock):
            raise TypeError("Camera clock must be callable.")
        self.max_age_s = float(max_age_s)
        self._clock = clock
        self._lock = RLock()
        self._frame: Any = None
        self._received_at: float | None = None
        self._sequence = 0

    def update_message(self, message: Any) -> Any:
        frame = ros2_image_to_array(message)
        now = self._clock()
        if not isfinite(now) or now < 0:
            raise RuntimeError("Camera receive clock is invalid.")
        with self._lock:
            if self._received_at is not None and now < self._received_at:
                self._frame = None
                self._received_at = None
                raise RuntimeError("Camera receive clock moved backwards.")
            self._sequence += 1
            self._frame = frame
            self._received_at = now
            return frame.copy()

    def read_frame(self) -> Any:
        with self._lock:
            if self._frame is None or self._received_at is None:
                raise RuntimeError("No ROS 2 camera frame has been received.")
            now = self._clock()
            if not isfinite(now) or now < self._received_at:
                self._frame = None
                self._received_at = None
                raise RuntimeError("Camera clock fault; cached frame invalidated.")
            if now - self._received_at > self.max_age_s:
                self._frame = None
                self._received_at = None
                raise RuntimeError("ROS 2 camera frame is stale.")
            return self._frame.copy()

    @property
    def sequence(self) -> int:
        with self._lock:
            return self._sequence


def create_ros2_camera_node(
    *,
    topic: str = "/camera/image_raw",
    node_name: str = "rox_camera_bridge",
    max_age_s: float = 0.5,
) -> tuple[Any, Ros2ImageFrameSource]:
    """Create an optional rclpy Image subscription node."""
    if not isinstance(topic, str) or not topic.startswith("/"):
        raise ValueError("ROS 2 camera topic must be an absolute topic name.")
    try:
        from rclpy.node import Node
        from sensor_msgs.msg import Image
    except ImportError as exc:
        raise RuntimeError("ROS 2 Python packages rclpy and sensor_msgs are required.") from exc
    source = Ros2ImageFrameSource(max_age_s=max_age_s)

    class _CameraNode(Node):
        def __init__(self) -> None:
            super().__init__(node_name)
            self._subscription = self.create_subscription(Image, topic, self._on_image, 10)

        def _on_image(self, message: Any) -> None:
            try:
                source.update_message(message)
            except (ValueError, RuntimeError) as exc:
                self.get_logger().warning(f"Rejected camera frame: {exc}")

    return _CameraNode(), source

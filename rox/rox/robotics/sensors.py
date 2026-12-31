from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from typing import Iterable, Protocol


@dataclass(frozen=True)
class LaserScan:
    """Transport-neutral 2D range scan; distances are metres, angles radians."""

    ranges_m: tuple[float, ...]
    angle_min_rad: float
    angle_increment_rad: float
    range_min_m: float
    range_max_m: float
    sequence: int = 0

    @classmethod
    def create(
        cls,
        ranges_m: Iterable[float],
        *,
        angle_min_rad: float,
        angle_increment_rad: float,
        range_min_m: float,
        range_max_m: float,
        sequence: int = 0,
    ) -> "LaserScan":
        values = tuple(float(value) for value in ranges_m)
        scalars = (angle_min_rad, angle_increment_rad, range_min_m, range_max_m)
        if not values or not all(isfinite(float(value)) for value in scalars):
            raise ValueError("A scan needs samples and finite angular/range metadata.")
        if angle_increment_rad == 0 or range_min_m < 0 or range_max_m <= range_min_m:
            raise ValueError("Invalid scan angle increment or range bounds.")
        if isinstance(sequence, bool) or not isinstance(sequence, int) or sequence < 0:
            raise ValueError("Scan sequence must be a non-negative integer.")
        if any(not isfinite(value) or value < 0 for value in values):
            raise ValueError("Range samples must be finite and non-negative.")
        return cls(values, float(angle_min_rad), float(angle_increment_rad),
                   float(range_min_m), float(range_max_m), sequence)

    @property
    def valid_ranges_m(self) -> tuple[float, ...]:
        return tuple(
            value for value in self.ranges_m
            if self.range_min_m <= value <= self.range_max_m
        )

    def nearest_obstacle_m(self, *, ignore_below_m: float = 0.0) -> float | None:
        if not isfinite(ignore_below_m) or ignore_below_m < 0:
            raise ValueError("ignore_below_m must be finite and non-negative.")
        values = [value for value in self.valid_ranges_m if value >= ignore_below_m]
        return min(values) if values else None

    def obstacle_detected(self, threshold_m: float) -> bool:
        if not isfinite(threshold_m) or threshold_m <= 0:
            raise ValueError("Obstacle threshold must be finite and positive.")
        nearest = self.nearest_obstacle_m()
        return nearest is not None and nearest <= threshold_m


class LidarSource(Protocol):
    """Hardware-neutral source contract for simulated or physical 2D LiDAR."""

    def read_scan(self) -> LaserScan:
        """Return one validated scan with distances in metres and angles in radians."""
        ...


@dataclass(frozen=True)
class BatterySample:
    voltage_v: float
    current_a: float
    percentage: float
    sampled_at_s: float

    def __post_init__(self) -> None:
        values = (self.voltage_v, self.current_a, self.percentage, self.sampled_at_s)
        if not all(isfinite(value) for value in values):
            raise ValueError("Battery readings must be finite.")
        if self.voltage_v < 0 or not 0 <= self.percentage <= 100 or self.sampled_at_s < 0:
            raise ValueError("Battery voltage, percentage, or timestamp is out of range.")


@dataclass(frozen=True)
class ImuSample:
    acceleration_m_s2: tuple[float, float, float]
    angular_velocity_rad_s: tuple[float, float, float]
    sampled_at_s: float

    def __post_init__(self) -> None:
        values = (*self.acceleration_m_s2, *self.angular_velocity_rad_s, self.sampled_at_s)
        if len(self.acceleration_m_s2) != 3 or len(self.angular_velocity_rad_s) != 3:
            raise ValueError("IMU acceleration and angular velocity must be 3D vectors.")
        if not all(isfinite(value) for value in values) or self.sampled_at_s < 0:
            raise ValueError("IMU readings must be finite and timestamp non-negative.")


@dataclass(frozen=True)
class CameraFrameStatus:
    width: int
    height: int
    fps: float
    sampled_at_s: float
    healthy: bool = True

    def __post_init__(self) -> None:
        if self.width <= 0 or self.height <= 0:
            raise ValueError("Camera frame dimensions must be positive.")
        if not isfinite(self.fps) or self.fps <= 0:
            raise ValueError("Camera FPS must be finite and positive.")
        if not isfinite(self.sampled_at_s) or self.sampled_at_s < 0:
            raise ValueError("Camera timestamp must be finite and non-negative.")

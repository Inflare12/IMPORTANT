from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from threading import RLock
from time import monotonic
from typing import Callable


@dataclass(frozen=True)
class SensorStatus:
    name: str
    healthy: bool
    age_s: float | None
    value: dict
    error: str | None = None


class TelemetryRegistry:
    """Thread-safe sensor cache; stale/missing readings are never called healthy."""

    def __init__(self, *, clock: Callable[[], float] = monotonic) -> None:
        self._clock = clock
        self._lock = RLock()
        self._samples: dict[str, tuple[float, dict]] = {}

    def update(self, name: str, value: dict) -> None:
        if not name or len(name) > 64 or not isinstance(value, dict):
            raise ValueError("A sensor name and dictionary payload are required.")
        # Reject NaN/Infinity recursively through JSON's strict encoder.
        import json
        json.dumps(value, allow_nan=False)
        with self._lock:
            self._samples[name] = (self._clock(), dict(value))

    def mark_error(self, name: str, message: str) -> None:
        self.update(name, {"error": str(message)[:300]})

    def status(self, name: str, *, max_age_s: float) -> SensorStatus:
        if max_age_s <= 0:
            raise ValueError("Sensor freshness limit must be positive.")
        with self._lock:
            sample = self._samples.get(name)
        if sample is None:
            return SensorStatus(name, False, None, {}, "No sample received.")
        timestamp, value = sample
        age = max(0.0, self._clock() - timestamp)
        error = value.get("error")
        healthy = age <= max_age_s and not error
        return SensorStatus(name, healthy, age, value, str(error) if error else None)

    def snapshot(self, freshness: dict[str, float]) -> dict[str, dict]:
        return {
            name: {
                "healthy": status.healthy,
                "age_s": status.age_s,
                "value": status.value,
                "error": status.error,
            }
            for name, limit in freshness.items()
            for status in [self.status(name, max_age_s=limit)]
        }

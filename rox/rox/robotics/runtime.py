from __future__ import annotations

from math import isfinite
from typing import Any

from rox.robotics.contracts import RobotCommand
from rox.robotics.controller import RobotController
from rox.robotics.leases import ControlLeaseManager, LeaseSnapshot
from rox.robotics.telemetry import TelemetryRegistry


class RobotRuntime:
    """Shared safety-gated command path for teleoperation, replay and policy inference."""

    def __init__(
        self,
        controller: RobotController,
        *,
        leases: ControlLeaseManager | None = None,
        telemetry: TelemetryRegistry | None = None,
        required_sensor_freshness: dict[str, float] | None = None,
    ) -> None:
        self.controller = controller
        self.leases = leases or ControlLeaseManager()
        self.telemetry = telemetry or TelemetryRegistry()
        self.required_sensor_freshness = dict(required_sensor_freshness or {})
        for name, max_age_s in self.required_sensor_freshness.items():
            if not isinstance(name, str) or not name.strip():
                raise ValueError("Required sensor names must be non-empty strings.")
            if isinstance(max_age_s, bool) or not isinstance(max_age_s, (int, float)) or not isfinite(max_age_s) or max_age_s <= 0:
                raise ValueError("Required sensor freshness limits must be finite and positive.")

    def arm(self, *, operator_confirmed: bool) -> None:
        self.controller.safety.arm(operator_confirmed=operator_confirmed)

    def acquire_control(self, owner: str, *, ttl_s: float = 0.35) -> LeaseSnapshot:
        return self.leases.acquire(owner, ttl_s=ttl_s)

    def refresh_control(self, token: str, *, ttl_s: float = 0.35) -> LeaseSnapshot:
        return self.leases.refresh(token, ttl_s=ttl_s)

    def command(self, token: str, command: RobotCommand) -> dict[str, Any]:
        try:
            return self.leases.execute_if_valid(token, lambda: self.controller.send(command))
        except PermissionError as exc:
            if not self.leases.valid(token) and self.controller.safety.state.value == "armed":
                self.controller.stop()
            raise PermissionError("No active control lease or safety permission; command rejected.") from exc
        except RuntimeError as exc:
            if self.controller.safety.state.value == "armed":
                self.controller.stop()
            raise PermissionError("Control lease clock fault; command rejected.") from exc

    def release_control(self, token: str) -> bool:
        released = self.leases.release(token)
        if released:
            self.controller.stop()
        return released

    def tick(self, *, watchdog_timeout_s: float = 0.75) -> str:
        try:
            lease_expired = self.leases.expire()
        except RuntimeError:
            if self.controller.safety.state.value == "armed":
                self.controller.stop()
            return "control_lease_clock_fault"
        if lease_expired:
            self.controller.stop()
            return "control_lease_expired"
        if self.controller.check_watchdog(watchdog_timeout_s):
            return "command_watchdog_expired"
        for name, max_age_s in self.required_sensor_freshness.items():
            if not self.telemetry.status(name, max_age_s=max_age_s).healthy:
                self.leases.clear()
                self.controller.stop()
                return f"sensor_unhealthy:{name}"
        return "ok"

    def emergency_stop(self, reason: str = "Emergency stop requested.") -> None:
        self.leases.clear()
        self.controller.emergency_stop(reason)

    def observe(self, *, freshness: dict[str, float] | None = None) -> dict[str, Any]:
        return {
            "safety": {
                "state": self.controller.safety.state.value,
                "reason": self.controller.safety.reason,
            },
            "sensors": self.telemetry.snapshot(freshness or {}),
        }

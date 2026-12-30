from __future__ import annotations

from typing import Any

from rox.robotics.contracts import RobotCommand
from rox.robotics.controller import RobotController
from rox.robotics.leases import ControlLeaseManager, LeaseSnapshot
from rox.robotics.telemetry import TelemetryRegistry


class RobotRuntime:
    """Shared command path for teleoperation, replay and policy inference.

    This runtime deliberately accepts an already-constructed CommandSink.
    Simulator and hardware transports remain separate adapters; all commands
    pass through the same safety supervisor owned by RobotController.
    """

    def __init__(
        self,
        controller: RobotController,
        *,
        leases: ControlLeaseManager | None = None,
        telemetry: TelemetryRegistry | None = None,
    ) -> None:
        self.controller = controller
        self.leases = leases or ControlLeaseManager()
        self.telemetry = telemetry or TelemetryRegistry()

    def arm(self, *, operator_confirmed: bool) -> None:
        self.controller.safety.arm(operator_confirmed=operator_confirmed)

    def acquire_control(self, owner: str, *, ttl_s: float = 0.35) -> LeaseSnapshot:
        return self.leases.acquire(owner, ttl_s=ttl_s)

    def refresh_control(self, token: str, *, ttl_s: float = 0.35) -> LeaseSnapshot:
        return self.leases.refresh(token, ttl_s=ttl_s)

    def command(self, token: str, command: RobotCommand) -> dict[str, Any]:
        if not self.leases.valid(token):
            if self.controller.safety.state.value == "armed":
                self.controller.stop()
            raise PermissionError("No active control lease; command rejected and robot stopped.")
        return self.controller.send(command)

    def release_control(self, token: str) -> bool:
        released = self.leases.release(token)
        if released:
            self.controller.stop()
        return released

    def tick(self, *, watchdog_timeout_s: float = 0.75) -> str:
        """Run from the host loop; returns the safety event that occurred."""
        if self.leases.expire():
            self.controller.stop()
            return "control_lease_expired"
        if self.controller.check_watchdog(watchdog_timeout_s):
            return "command_watchdog_expired"
        return "ok"

    def emergency_stop(self, reason: str = "Emergency stop requested.") -> None:
        self.leases.clear()
        self.controller.emergency_stop(reason)

    def observe(self, *, freshness: dict[str, float] | None = None) -> dict[str, Any]:
        limits = freshness or {}
        return {
            "safety": {
                "state": self.controller.safety.state.value,
                "reason": self.controller.safety.reason,
            },
            "sensors": self.telemetry.snapshot(limits),
        }

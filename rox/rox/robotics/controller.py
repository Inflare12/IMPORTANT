from __future__ import annotations

from typing import Any

from rox.robotics.contracts import CommandSink, RobotCommand
from rox.robotics.safety import SafetySupervisor


class RobotController:
    """Single command gate shared by teleoperation, replay and policy rollout."""

    def __init__(self, sink: CommandSink, safety: SafetySupervisor) -> None:
        self.sink = sink
        self.safety = safety

    def send(self, command: RobotCommand) -> dict[str, Any]:
        self.safety.validate(command)
        result = self.sink.send(command)
        self.safety.note_command()
        return result

    def stop(self) -> None:
        try:
            self.sink.stop()
        except Exception:
            self.safety.emergency_stop("Stop command failed; E-stop remains latched.")
            raise
        if self.safety.state.value != "estop":
            self.safety.disarm("Stopped by controller.")

    def emergency_stop(self, reason: str = "Emergency stop requested.") -> None:
        self.safety.emergency_stop(reason)
        self.sink.stop()

    def check_watchdog(self, timeout_s: float) -> bool:
        """Call from the runtime loop; on expiry, latch E-stop and issue a stop."""
        if not self.safety.watchdog_expired(timeout_s):
            return False
        self.sink.stop()
        return True

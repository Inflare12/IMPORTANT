from __future__ import annotations

from enum import Enum
from math import isfinite
from time import monotonic
from typing import Callable

from rox.robotics.contracts import JointLimit, RobotCommand


class SafetyState(str, Enum):
    DISARMED = "disarmed"
    ARMED = "armed"
    ESTOP = "estop"


class SafetySupervisor:
    """Conservative software interlock. It is not a substitute for physical safety circuits."""

    def __init__(
        self,
        joint_limits: dict[str, JointLimit] | None = None,
        *,
        max_base_component: float = 0.25,
        max_yaw_component: float = 0.25,
        clock: Callable[[], float] = monotonic,
    ) -> None:
        for name, value in (("max_base_component", max_base_component), ("max_yaw_component", max_yaw_component)):
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value) or value <= 0:
                raise ValueError(f"{name} must be finite and positive.")
        if not callable(clock):
            raise TypeError("clock must be callable.")
        self.joint_limits = joint_limits or {}
        self.max_base_component = max_base_component
        self.max_yaw_component = max_yaw_component
        self._clock = clock
        self.state = SafetyState.DISARMED
        self.reason = "Awaiting operator arming."
        self._last_command_at: float | None = None

    def _read_clock(self) -> float:
        try:
            now = self._clock()
        except Exception as exc:
            self.emergency_stop("Safety clock failed.")
            raise RuntimeError("Safety clock failed; E-stop latched.") from exc
        if isinstance(now, bool) or not isinstance(now, (int, float)) or not isfinite(now):
            self.emergency_stop("Safety clock returned an invalid timestamp.")
            raise RuntimeError("Safety clock returned a non-finite timestamp; E-stop latched.")
        return float(now)

    def arm(self, *, operator_confirmed: bool) -> None:
        if self.state is SafetyState.ESTOP:
            raise PermissionError("E-stop is latched; reset it before arming.")
        if operator_confirmed is not True:
            raise PermissionError("Explicit operator confirmation is required.")
        now = self._read_clock()
        self.state = SafetyState.ARMED
        self.reason = "Armed by operator."
        self._last_command_at = now

    def disarm(self, reason: str = "Operator disarmed.") -> None:
        self.state = SafetyState.DISARMED
        self.reason = reason
        self._last_command_at = None

    def emergency_stop(self, reason: str = "Emergency stop requested.") -> None:
        self.state = SafetyState.ESTOP
        self.reason = reason
        self._last_command_at = None

    def reset_estop(self, *, operator_confirmed: bool) -> None:
        if self.state is not SafetyState.ESTOP:
            return
        if operator_confirmed is not True:
            raise PermissionError("E-stop reset requires explicit operator confirmation.")
        self.state = SafetyState.DISARMED
        self.reason = "E-stop reset; robot remains disarmed."

    def validate(self, command: RobotCommand) -> None:
        if self.state is not SafetyState.ARMED:
            raise PermissionError(f"Motion blocked while safety state is {self.state.value}.")
        if command.deadman is not True:
            raise PermissionError("Dead-man control is not active.")
        if not command.source or len(command.source) > 64:
            raise ValueError("Command source must be 1-64 characters.")

        for name, value in command.joints.items():
            if name not in self.joint_limits:
                raise ValueError(f"Joint '{name}' has no configured safety limits.")
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
                raise ValueError(f"Joint target '{name}' must be finite.")
            limit = self.joint_limits[name]
            if not limit.minimum <= value <= limit.maximum:
                raise ValueError(f"Joint target '{name}' is outside configured limits.")

        allowed_base = {"forward", "lateral", "yaw"}
        if set(command.base) - allowed_base:
            raise ValueError("Base command contains unsupported axes.")
        for axis, value in command.base.items():
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not isfinite(value):
                raise ValueError(f"Base axis '{axis}' must be finite.")
            limit = self.max_yaw_component if axis == "yaw" else self.max_base_component
            if abs(value) > limit:
                raise ValueError(f"Base axis '{axis}' exceeds the configured software limit.")

    def note_command(self) -> None:
        if self.state is not SafetyState.ARMED:
            raise PermissionError("Cannot refresh the command watchdog while disarmed.")
        now = self._read_clock()
        if self._last_command_at is not None and now < self._last_command_at:
            self.emergency_stop("Safety clock moved backwards.")
            raise RuntimeError("Safety clock moved backwards; E-stop latched.")
        self._last_command_at = now

    def watchdog_expired(self, timeout_s: float) -> bool:
        if isinstance(timeout_s, bool) or not isinstance(timeout_s, (int, float)) or not isfinite(timeout_s) or timeout_s <= 0:
            raise ValueError("Watchdog timeout must be finite and positive.")
        if self.state is not SafetyState.ARMED or self._last_command_at is None:
            return False
        now = self._read_clock()
        elapsed = now - self._last_command_at
        if elapsed < 0:
            self.emergency_stop("Safety clock moved backwards.")
            return True
        if elapsed > timeout_s:
            self.emergency_stop("Command watchdog expired.")
            return True
        return False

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
        if max_base_component <= 0 or max_yaw_component <= 0:
            raise ValueError("Motion limits must be positive.")
        self.joint_limits = joint_limits or {}
        self.max_base_component = max_base_component
        self.max_yaw_component = max_yaw_component
        self._clock = clock
        self.state = SafetyState.DISARMED
        self.reason = "Awaiting operator arming."
        self._last_command_at: float | None = None

    def arm(self, *, operator_confirmed: bool) -> None:
        if self.state is SafetyState.ESTOP:
            raise PermissionError("E-stop is latched; reset it before arming.")
        if operator_confirmed is not True:
            raise PermissionError("Explicit operator confirmation is required.")
        self.state = SafetyState.ARMED
        self.reason = "Armed by operator."
        self._last_command_at = self._clock()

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
        self._last_command_at = self._clock()

    def watchdog_expired(self, timeout_s: float) -> bool:
        if timeout_s <= 0:
            raise ValueError("Watchdog timeout must be positive.")
        if self.state is not SafetyState.ARMED or self._last_command_at is None:
            return False
        if self._clock() - self._last_command_at > timeout_s:
            self.emergency_stop("Command watchdog expired.")
            return True
        return False

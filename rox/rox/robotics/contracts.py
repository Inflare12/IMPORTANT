from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class JointLimit:
    minimum: float
    maximum: float

    def __post_init__(self) -> None:
        if self.minimum >= self.maximum:
            raise ValueError("Joint minimum must be lower than maximum.")


@dataclass(frozen=True)
class RobotCommand:
    """Normalized mobile-base request plus joint targets in radians/metres."""
    joints: dict[str, float] = field(default_factory=dict)
    base: dict[str, float] = field(default_factory=dict)
    deadman: bool = False
    source: str = "operator"

    def to_dict(self) -> dict[str, Any]:
        return {
            "joints": dict(self.joints),
            "base": dict(self.base),
            "deadman": self.deadman,
            "source": self.source,
        }


class CommandSink:
    """Structural interface implemented by a simulator or a future hardware adapter."""

    def send(self, command: RobotCommand) -> dict[str, Any]:
        raise NotImplementedError

    def stop(self) -> None:
        raise NotImplementedError

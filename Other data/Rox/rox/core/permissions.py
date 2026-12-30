from __future__ import annotations

from enum import Enum


class PermissionLevel(str, Enum):
    READ_ONLY = "read_only"
    MODIFY = "modify"
    EXECUTE = "execute"
    HIGH_RISK = "high_risk"


class PermissionManager:
    """Central policy gate for agent actions."""

    def __init__(self) -> None:
        self.level = PermissionLevel.READ_ONLY

    def can(self, required: PermissionLevel) -> bool:
        order = {
            PermissionLevel.READ_ONLY: 0,
            PermissionLevel.MODIFY: 1,
            PermissionLevel.EXECUTE: 2,
            PermissionLevel.HIGH_RISK: 3,
        }
        return order[self.level] >= order[required]

    def set_level(self, level: PermissionLevel) -> None:
        self.level = level

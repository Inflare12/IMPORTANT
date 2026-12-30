from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Any


class ExecutionState(str, Enum):
    IDLE = "idle"
    UNDERSTANDING = "understanding"
    PLANNING = "planning"
    WAITING_FOR_APPROVAL = "waiting_for_approval"
    EXECUTING = "executing"
    OBSERVING = "observing"
    VERIFYING = "verifying"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass(frozen=True)
class ActionResult:
    success: bool
    message: str
    data: dict[str, Any] | None = None

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any


@dataclass(frozen=True)
class ROXEvent:
    type: str
    payload: dict[str, Any]
    timestamp: str

    @classmethod
    def create(cls, event_type: str, **payload: Any) -> "ROXEvent":
        return cls(
            type=event_type,
            payload=payload,
            timestamp=datetime.now(timezone.utc).isoformat(),
        )

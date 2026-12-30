"""Structured, privacy-conscious diagnostics for ROX simulation training."""
from __future__ import annotations

import json
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class TrainingEvent:
    timestamp: float
    subsystem: str
    event: str
    severity: str = "info"
    task_id: str | None = None
    episode_id: str | None = None
    details: dict[str, Any] = field(default_factory=dict)


class TrainingDiagnostics:
    """Append-only JSONL event log; never stores raw audio, images, or personal data."""

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def record(
        self,
        subsystem: str,
        event: str,
        *,
        severity: str = "info",
        task_id: str | None = None,
        episode_id: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> TrainingEvent:
        if severity not in {"debug", "info", "warning", "error", "critical"}:
            raise ValueError(f"Unsupported severity: {severity}")
        item = TrainingEvent(
            timestamp=time.time(),
            subsystem=subsystem,
            event=event,
            severity=severity,
            task_id=task_id,
            episode_id=episode_id,
            details=details or {},
        )
        with self.path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(asdict(item), ensure_ascii=False, allow_nan=False) + "\n")
        return item

    def read(self) -> list[TrainingEvent]:
        if not self.path.exists():
            return []
        events: list[TrainingEvent] = []
        for line_number, line in enumerate(self.path.read_text(encoding="utf-8").splitlines(), 1):
            try:
                raw = json.loads(line)
                events.append(TrainingEvent(**raw))
            except (json.JSONDecodeError, TypeError) as exc:
                raise ValueError(f"Invalid diagnostics record at line {line_number}") from exc
        return events

    def summary(self) -> dict[str, Any]:
        events = self.read()
        counts: dict[str, int] = {}
        failures: list[dict[str, Any]] = []
        for item in events:
            counts[item.subsystem] = counts.get(item.subsystem, 0) + 1
            if item.severity in {"error", "critical"}:
                failures.append(asdict(item))
        return {"total_events": len(events), "by_subsystem": counts, "failures": failures}

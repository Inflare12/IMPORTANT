from __future__ import annotations

import json
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4
from typing import Any

@dataclass(frozen=True)
class MemoryItem:
    kind: str
    content: str
    source: str = "rox"
    confidence: float = 1.0
    id: str = ""
    created_at: str = ""
    updated_at: str = ""

    def __post_init__(self) -> None:
        now = datetime.now(timezone.utc).isoformat()
        if not self.id:
            object.__setattr__(self, "id", uuid4().hex)
        if not self.created_at:
            object.__setattr__(self, "created_at", now)
        if not self.updated_at:
            object.__setattr__(self, "updated_at", now)

class MemoryStore:
    """Persistent, inspectable project memory. Facts are stored as records, not prompt text."""

    def __init__(self, project_root: Path):
        self.root = project_root.resolve() / ".rox"
        self.path = self.root / "memory.jsonl"
        self.root.mkdir(parents=True, exist_ok=True)

    def add(self, item: MemoryItem) -> MemoryItem:
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(asdict(item), sort_keys=True) + "\n")
        return item

    def list(self, kind: str | None = None, limit: int = 100) -> list[MemoryItem]:
        if not self.path.exists():
            return []
        rows: list[MemoryItem] = []
        for line in self.path.read_text(encoding="utf-8").splitlines()[-max(1, limit * 4):]:
            try:
                data = json.loads(line)
                item = MemoryItem(**data)
                if kind is None or item.kind == kind:
                    rows.append(item)
            except (json.JSONDecodeError, TypeError):
                continue
        return rows[-limit:]

    def search(self, query: str, limit: int = 20) -> list[MemoryItem]:
        terms = {t.lower() for t in query.split() if t.strip()}
        scored = []
        for item in self.list(limit=500):
            text = f"{item.kind} {item.content}".lower()
            score = sum(term in text for term in terms)
            if score:
                scored.append((score, item.updated_at, item))
        scored.sort(key=lambda x: (x[0], x[1]), reverse=True)
        return [x[2] for x in scored[:limit]]

    def export(self) -> list[dict[str, Any]]:
        return [asdict(x) for x in self.list(limit=10000)]

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any


@dataclass
class ProjectState:
    project: dict[str, Any] = field(default_factory=dict)
    robot: dict[str, Any] = field(default_factory=dict)
    simulator: dict[str, Any] = field(default_factory=dict)
    task: dict[str, Any] = field(default_factory=dict)
    ai: dict[str, Any] = field(default_factory=dict)


@dataclass
class MemoryEntry:
    kind: str
    content: str
    source: str = ""
    tags: list[str] = field(default_factory=list)


class ProjectStateStore:
    """Persists small structured state separately from experiment records."""

    def __init__(self, project_root: Path):
        self.root = project_root.resolve() / ".rox"
        self.root.mkdir(parents=True, exist_ok=True)
        self.state_path = self.root / "project.json"
        self.memory_path = self.root / "memory.json"

    def load(self) -> ProjectState:
        if not self.state_path.is_file():
            return ProjectState()
        return ProjectState(**json.loads(self.state_path.read_text(encoding="utf-8")))

    def save(self, state: ProjectState) -> Path:
        self.state_path.write_text(
            json.dumps(asdict(state), indent=2, sort_keys=True),
            encoding="utf-8",
        )
        return self.state_path

    def add_memory(self, entry: MemoryEntry) -> Path:
        entries: list[dict[str, Any]] = []
        if self.memory_path.is_file():
            entries = json.loads(self.memory_path.read_text(encoding="utf-8"))
        entries.append(asdict(entry))
        self.memory_path.write_text(
            json.dumps(entries, indent=2, sort_keys=True),
            encoding="utf-8",
        )
        return self.memory_path

    def memory(self) -> list[MemoryEntry]:
        if not self.memory_path.is_file():
            return []
        return [MemoryEntry(**item) for item in json.loads(
            self.memory_path.read_text(encoding="utf-8")
        )]

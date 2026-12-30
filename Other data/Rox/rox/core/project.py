from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass
class ProjectContext:
    root: Path

    def __post_init__(self) -> None:
        self.root = self.root.expanduser().resolve()

    def summary(self) -> str:
        exists = self.root.exists()
        return (
            f"Project: {self.root.name or self.root}\n"
            f"Root: {self.root}\n"
            f"Exists: {exists}\n"
            f"Files: {self._count_files()}"
        )

    def inspect(self) -> str:
        if not self.root.exists():
            return f"Project root does not exist: {self.root}"

        entries = []
        for path in sorted(
            (p for p in self.root.iterdir() if p.name != ".rox"),
            key=lambda p: (p.is_file(), p.name.lower()),
        )[:40]:
            marker = "FILE" if path.is_file() else "DIR "
            entries.append(f"{marker}  {path.name}")

        return "Project contents:\n" + ("\n".join(entries) if entries else "(empty)")

    def _count_files(self) -> int:
        if not self.root.exists():
            return 0
        return sum(
            1 for p in self.root.rglob("*")
            if p.is_file() and ".rox" not in p.parts
        )

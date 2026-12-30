from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any
import json

from rox.core.git import GitWorkspace


@dataclass(frozen=True)
class ProjectContextSnapshot:
    """Compact, model-safe description of the selected workspace."""

    project_name: str
    root_name: str
    simulator: str | None
    file_count: int
    important_files: tuple[str, ...] = ()
    recent_git: tuple[str, ...] = ()
    state: dict[str, Any] = field(default_factory=dict)
    notes: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def to_prompt(self) -> str:
        return json.dumps(self.to_dict(), indent=2, sort_keys=True)


class ContextBuilder:
    """Retrieve only high-value project facts for Loxy/model calls."""

    IGNORE_DIRS = {".git", ".rox", "__pycache__", ".venv", "venv", "node_modules"}
    IMPORTANT_NAMES = {
        "project.godot", "README.md", "pyproject.toml", "package.json",
        "requirements.txt", "Cargo.toml", "go.mod", "Dockerfile",
        "docker-compose.yml",
    }
    IMPORTANT_SUFFIXES = {
        ".gd", ".py", ".js", ".ts", ".tsx", ".jsx", ".cs", ".cpp", ".h",
        ".urdf", ".sdf", ".xml", ".yaml", ".yml", ".json",
    }
    PROTECTED_NAMES = {".env", ".env.local", ".env.production", ".git-credentials"}

    def __init__(self, root: Path, max_files: int = 80, max_git_entries: int = 8) -> None:
        self.root = root.expanduser().resolve()
        self.max_files = max_files
        self.max_git_entries = max_git_entries

    def build(self) -> ProjectContextSnapshot:
        files = self._important_files()
        simulator = self._detect_simulator(files)
        notes: list[str] = []
        if not self.root.exists():
            notes.append("Selected project root does not exist.")
        if simulator:
            notes.append(f"Detected simulator: {simulator}.")
        if any((self.root / name).exists() for name in self.PROTECTED_NAMES):
            notes.append("Environment/credential files exist; their contents are excluded.")
        return ProjectContextSnapshot(
            project_name=self.root.name or str(self.root),
            root_name=self.root.name,
            simulator=simulator,
            file_count=self._count_files(),
            important_files=tuple(files),
            recent_git=tuple(self._recent_git()),
            notes=tuple(notes),
        )

    def _walk_files(self) -> list[Path]:
        if not self.root.exists():
            return []
        return [
            path for path in self.root.rglob("*")
            if path.is_file()
            and not any(part in self.IGNORE_DIRS for part in path.parts)
            and path.name not in self.PROTECTED_NAMES
        ]

    def _important_files(self) -> list[str]:
        ranked = sorted(
            self._walk_files(),
            key=lambda p: (
                0 if p.name in self.IMPORTANT_NAMES else 1,
                0 if p.suffix.lower() in self.IMPORTANT_SUFFIXES else 1,
                len(p.parts),
                p.as_posix().lower(),
            ),
        )
        return [p.relative_to(self.root).as_posix() for p in ranked[: self.max_files]]

    def _count_files(self) -> int:
        return len(self._walk_files())

    def _detect_simulator(self, files: list[str]) -> str | None:
        lowered = {f.lower() for f in files}
        if "project.godot" in lowered:
            return "Godot"
        if any(f.endswith(".mjcf") or ("mujoco" in f and f.endswith(".xml")) for f in lowered):
            return "MuJoCo"
        if any("ros2" in f or f.endswith(".urdf") for f in lowered):
            return "ROS2/Gazebo"
        if any("webots" in f for f in lowered):
            return "Webots"
        if any("isaac" in f for f in lowered):
            return "Isaac"
        return None

    def _recent_git(self) -> list[str]:
        try:
            git = GitWorkspace(self.root)
            return [str(item) for item in git.log(self.max_git_entries)] if git.is_repository() else []
        except Exception:
            return []

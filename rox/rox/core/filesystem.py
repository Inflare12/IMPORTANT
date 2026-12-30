from __future__ import annotations

from pathlib import Path


class ProjectFileSystem:
    """Safe file access constrained to the selected project root."""

    PROTECTED_NAMES = {".env", ".env.local", ".env.production", ".git-credentials"}
    PROTECTED_DIRECTORIES = {".git", ".rox"}

    def __init__(self, root: Path):
        self.root = root.expanduser().resolve()

    def resolve(self, relative_path: str) -> Path:
        candidate = (self.root / relative_path).resolve()
        try:
            candidate.relative_to(self.root)
        except ValueError as exc:
            raise ValueError("Path escapes the selected project.") from exc

        relative_parts = candidate.relative_to(self.root).parts
        if any(part in self.PROTECTED_DIRECTORIES for part in relative_parts):
            raise PermissionError("Protected project metadata directory.")
        if candidate.name in self.PROTECTED_NAMES:
            raise PermissionError(f"Protected secret file: {candidate.name}")

        return candidate

    def read_text(self, relative_path: str) -> str:
        path = self.resolve(relative_path)
        if not path.is_file():
            raise FileNotFoundError(f"Project file does not exist: {relative_path}")
        return path.read_text(encoding="utf-8")

    def search(self, query: str, limit: int = 50) -> list[dict[str, str]]:
        if not query.strip():
            raise ValueError("Search query is required.")
        results: list[dict[str, str]] = []
        for path in self.root.rglob("*"):
            if not path.is_file() or ".rox" in path.parts or ".git" in path.parts:
                continue
            if len(results) >= limit:
                break
            try:
                text = path.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            if query.lower() in text.lower():
                results.append({"path": str(path.relative_to(self.root)), "match": query})
        return results

    def list_files(self, limit: int = 500) -> list[str]:
        files = []
        for path in self.root.rglob("*"):
            if path.is_file() and ".rox" not in path.parts and ".git" not in path.parts:
                files.append(str(path.relative_to(self.root)))
                if len(files) >= limit:
                    break
        return sorted(files)

    def write_text(self, relative_path: str, content: str) -> Path:
        path = self.resolve(relative_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

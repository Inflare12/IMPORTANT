from __future__ import annotations

import re
import subprocess
from pathlib import Path


class GitWorkspace:
    """Controlled Git operations; never invokes a shell."""

    _SAFE_REF = re.compile(r"^[A-Za-z0-9._/-]+$")

    def __init__(self, project_root: Path, timeout_seconds: float = 15.0):
        self.root = project_root.resolve()
        self.timeout_seconds = timeout_seconds

    def _run(self, *args: str) -> str:
        try:
            result = subprocess.run(
                ["git", *args],
                cwd=self.root,
                capture_output=True,
                text=True,
                timeout=self.timeout_seconds,
                check=True,
                shell=False,
            )
        except FileNotFoundError as exc:
            raise RuntimeError("Git executable was not found.") from exc
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError("Git operation timed out.") from exc
        except subprocess.CalledProcessError as exc:
            message = (exc.stderr or exc.stdout).strip()
            raise RuntimeError(message or "Git operation failed.") from exc
        return result.stdout.strip()

    def is_repository(self) -> bool:
        try:
            return Path(self._run("rev-parse", "--show-toplevel")).resolve() == self.root
        except RuntimeError:
            return False

    def status(self) -> str:
        return self._run("status", "--short", "--branch")

    def diff(self) -> str:
        return self._run("diff", "--no-ext-diff", "--", ".")

    def log(self, limit: int = 20) -> str:
        if not 1 <= limit <= 100:
            raise ValueError("Git log limit must be between 1 and 100.")
        return self._run("log", f"--max-count={limit}", "--oneline", "--decorate")

    def branch(self) -> str:
        return self._run("branch", "--show-current")

    def checkout(self, ref: str) -> str:
        if not ref or not self._SAFE_REF.fullmatch(ref) or ".." in ref:
            raise ValueError("Invalid Git branch/ref.")
        return self._run("switch", ref)

    def snapshot(self) -> str:
        return self._run("rev-parse", "HEAD")

    def rollback_file(self, relative_path: str) -> str:
        if not relative_path or relative_path.startswith("/") or ".." in Path(relative_path).parts:
            raise ValueError("Invalid project-relative path.")
        return self._run("restore", "--", relative_path)

    def commit(self, message: str) -> str:
        if not message.strip():
            raise ValueError("Commit message cannot be empty.")
        return self._run("commit", "-m", message.strip())

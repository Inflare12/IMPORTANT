from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import os
import subprocess
import time
from typing import Sequence


@dataclass(frozen=True)
class CommandResult:
    command: tuple[str, ...]
    returncode: int
    stdout: str
    stderr: str
    duration_ms: int
    timed_out: bool = False

    @property
    def ok(self) -> bool:
        return self.returncode == 0 and not self.timed_out

    def to_dict(self) -> dict[str, object]:
        return {
            "command": list(self.command),
            "returncode": self.returncode,
            "stdout": self.stdout,
            "stderr": self.stderr,
            "duration_ms": self.duration_ms,
            "timed_out": self.timed_out,
            "ok": self.ok,
        }


class ProjectTerminal:
    """Controlled subprocess execution rooted in the selected project.

    Commands are always argv sequences; shell parsing is intentionally disabled.
    """

    def __init__(self, root: Path) -> None:
        self.root = root.expanduser().resolve()

    def run(self, command: Sequence[str], timeout: int = 120) -> dict[str, object]:
        if not isinstance(command, (list, tuple)) or not command:
            raise ValueError("command must be a non-empty argv list.")
        argv = tuple(str(part) for part in command)
        if any(not part for part in argv):
            raise ValueError("command arguments cannot be empty.")
        timeout = max(1, min(int(timeout), 600))
        started = time.monotonic()
        try:
            completed = subprocess.run(
                list(argv),
                cwd=self.root,
                env=self._environment(),
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                shell=False,
                check=False,
            )
            result = CommandResult(
                argv,
                completed.returncode,
                completed.stdout[-100_000:],
                completed.stderr[-100_000:],
                int((time.monotonic() - started) * 1000),
            )
        except subprocess.TimeoutExpired as exc:
            result = CommandResult(
                argv,
                124,
                (exc.stdout or "")[-100_000:] if isinstance(exc.stdout, str) else "",
                (exc.stderr or "")[-100_000:] if isinstance(exc.stderr, str) else "",
                int((time.monotonic() - started) * 1000),
                timed_out=True,
            )
        return result.to_dict()

    def inspect(self) -> dict[str, object]:
        return {
            "cwd": str(self.root),
            "platform": os.name,
            "python": [os.sys.executable, "--version"],
        }

    @staticmethod
    def _environment() -> dict[str, str]:
        env = dict(os.environ)
        # Prevent child tools from accidentally inheriting interactive prompts.
        env.setdefault("PYTHONUNBUFFERED", "1")
        env.setdefault("GIT_TERMINAL_PROMPT", "0")
        return env

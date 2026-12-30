from __future__ import annotations

import json
import subprocess
import os
import threading
from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

@dataclass
class TrainingJob:
    command: list[str]
    id: str = field(default_factory=lambda: uuid4().hex)
    status: str = "queued"
    started_at: str | None = None
    finished_at: str | None = None
    return_code: int | None = None
    output: list[str] = field(default_factory=list)
    metrics: dict[str, float] = field(default_factory=dict)

class TrainingEngine:
    """Local process training engine with bounded lifecycle and persisted job records."""

    def __init__(self, project_root: Path):
        self.root = project_root.resolve() / ".rox" / "training"
        self.root.mkdir(parents=True, exist_ok=True)
        self.jobs: dict[str, TrainingJob] = {}
        self.processes: dict[str, subprocess.Popen[str]] = {}

    def start(self, command: list[str]) -> TrainingJob:
        if not command:
            raise ValueError("Training command cannot be empty.")
        executable = Path(command[0]).name.lower()
        allowed = {"python", "python3", "python.exe", "py", "py.exe"}
        if executable not in allowed:
            raise PermissionError("Training only accepts Python executables; shell commands are not allowed.")
        if any(part in {"&&", "||", "|", ";", ">", "<", "$"} for part in command):
            raise ValueError("Shell syntax is not allowed in training commands.")
        job = TrainingJob(command=list(command), status="running",
                          started_at=datetime.now(timezone.utc).isoformat())
        process = subprocess.Popen(
            job.command, cwd=self.root.parent.parent, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, bufsize=1
        )
        self.jobs[job.id] = job
        self.processes[job.id] = process
        threading.Thread(target=self._watch, args=(job.id,), daemon=True).start()
        self._save(job)
        return job

    def _watch(self, job_id: str) -> None:
        job = self.jobs[job_id]
        process = self.processes[job_id]
        if process.stdout is not None:
            for line in process.stdout:
                job.output.append(line.rstrip())
                if len(job.output) > 2000:
                    job.output = job.output[-2000:]
        code = process.wait()
        job.return_code = code
        job.status = "completed" if code == 0 else "failed"
        job.finished_at = datetime.now(timezone.utc).isoformat()
        self._save(job)

    def stop(self, job_id: str) -> None:
        process = self.processes.get(job_id)
        if process is None or process.poll() is not None:
            return
        process.terminate()

    def status(self, job_id: str) -> TrainingJob:
        if job_id not in self.jobs:
            path = self.root / f"{job_id}.json"
            if not path.exists():
                raise KeyError(job_id)
            self.jobs[job_id] = TrainingJob(**json.loads(path.read_text(encoding="utf-8")))
        return self.jobs[job_id]

    def _save(self, job: TrainingJob) -> None:
        (self.root / f"{job.id}.json").write_text(
            json.dumps(asdict(job), indent=2, sort_keys=True), encoding="utf-8"
        )

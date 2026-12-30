from __future__ import annotations

import json
import math
from datetime import datetime, timezone
from pathlib import Path
from time import monotonic
from typing import Any, Iterator
from uuid import uuid4


class EpisodeRecorder:
    """Local JSONL demonstration recorder with task and provenance metadata."""

    def __init__(self, dataset_root: Path) -> None:
        self.root = Path(dataset_root).expanduser().resolve()
        self._stream = None
        self._started = None
        self.episode_id: str | None = None
        self.frames = 0

    def start(self, *, task: str, robot_id: str, scene: str, features: dict[str, Any]) -> str:
        if self._stream is not None:
            raise RuntimeError("An episode is already being recorded.")
        if not all(isinstance(value, str) and value.strip() for value in (task, robot_id, scene)):
            raise ValueError("Task, robot ID and scene are required.")
        if not isinstance(features, dict):
            raise ValueError("Episode features must be a dictionary.")
        self.root.mkdir(parents=True, exist_ok=True)
        self.episode_id = uuid4().hex
        episode_dir = self.root / self.episode_id
        episode_dir.mkdir()
        metadata = {
            "schema_version": 1,
            "episode_id": self.episode_id,
            "task": task,
            "robot_id": robot_id,
            "scene": scene,
            "features": features,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "format": "rox-jsonl-v1",
            "status": "recording",
        }
        (episode_dir / "metadata.json").write_text(
            json.dumps(metadata, indent=2, allow_nan=False), encoding="utf-8"
        )
        self._stream = (episode_dir / "frames.jsonl").open("w", encoding="utf-8")
        self._started = monotonic()
        self.frames = 0
        return self.episode_id

    def record(self, *, observation: dict[str, Any], action: dict[str, Any], success: bool | None = None) -> None:
        if self._stream is None or self._started is None:
            raise RuntimeError("Start an episode before recording frames.")
        if not isinstance(observation, dict) or not isinstance(action, dict):
            raise ValueError("Observation and action must be dictionaries.")
        frame = {
            "index": self.frames,
            "elapsed_s": monotonic() - self._started,
            "observation": observation,
            "action": action,
            "success": success,
        }
        encoded = json.dumps(frame, allow_nan=False, separators=(",", ":"))
        self._stream.write(encoded + "\n")
        self._stream.flush()
        self.frames += 1

    def finish(self, *, outcome: str) -> dict[str, Any]:
        if self._stream is None or self.episode_id is None:
            raise RuntimeError("No active episode.")
        if outcome not in {"success", "failure", "aborted", "unknown"}:
            raise ValueError("Outcome must be success, failure, aborted or unknown.")
        episode_id = self.episode_id
        episode_dir = self.root / episode_id
        self._stream.close()
        self._stream = None
        self._started = None
        metadata_path = episode_dir / "metadata.json"
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        metadata.update({
            "status": "finished",
            "outcome": outcome,
            "frame_count": self.frames,
            "finished_at": datetime.now(timezone.utc).isoformat(),
        })
        metadata_path.write_text(json.dumps(metadata, indent=2, allow_nan=False), encoding="utf-8")
        self.episode_id = None
        return {"episode_id": episode_id, "frames": self.frames, "outcome": outcome}

    def abort(self) -> None:
        if self._stream is not None and self.episode_id is not None:
            episode_dir = self.root / self.episode_id
            self._stream.close()
            metadata_path = episode_dir / "metadata.json"
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
            metadata.update({
                "status": "aborted",
                "outcome": "aborted",
                "frame_count": self.frames,
                "finished_at": datetime.now(timezone.utc).isoformat(),
            })
            metadata_path.write_text(json.dumps(metadata, indent=2, allow_nan=False), encoding="utf-8")
        self._stream = None
        self._started = None
        self.episode_id = None


def audit_episode(path: Path) -> dict[str, Any]:
    episode_dir = Path(path)
    metadata_path = episode_dir / "metadata.json"
    frames_path = episode_dir / "frames.jsonl"
    issues: list[str] = []
    if not metadata_path.is_file() or not frames_path.is_file():
        return {"valid": False, "frames": 0, "issues": ["Missing metadata.json or frames.jsonl."]}
    try:
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        if metadata.get("schema_version") != 1 or metadata.get("format") != "rox-jsonl-v1":
            issues.append("Unsupported episode schema.")
        if metadata.get("status") == "recording":
            issues.append("Episode was not finalized.")
        count = 0
        previous_elapsed = -1.0
        with frames_path.open("r", encoding="utf-8") as stream:
            for line_number, line in enumerate(stream, 1):
                try:
                    frame = json.loads(line)
                    elapsed = float(frame["elapsed_s"])
                    if not math.isfinite(elapsed) or elapsed < previous_elapsed:
                        issues.append(f"Non-monotonic or invalid timestamp at line {line_number}.")
                    if frame.get("index") != count:
                        issues.append(f"Unexpected frame index at line {line_number}.")
                    if not isinstance(frame.get("observation"), dict) or not isinstance(frame.get("action"), dict):
                        issues.append(f"Malformed observation/action at line {line_number}.")
                    previous_elapsed = elapsed
                    count += 1
                except (ValueError, TypeError, KeyError, json.JSONDecodeError):
                    issues.append(f"Invalid frame at line {line_number}.")
        if metadata.get("frame_count") is not None and metadata.get("frame_count") != count:
            issues.append("Metadata frame count does not match recorded frames.")
        return {"valid": not issues and count > 0, "frames": count, "issues": issues}
    except (OSError, json.JSONDecodeError) as exc:
        return {"valid": False, "frames": 0, "issues": [str(exc)]}


class EpisodeReplay:
    """Validated sequential reader for a finalized ROX demonstration episode."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path).expanduser().resolve()
        audit = audit_episode(self.path)
        if not audit["valid"]:
            raise ValueError("Episode failed audit: " + "; ".join(audit["issues"]))
        self.frame_count = audit["frames"]

    def __iter__(self) -> Iterator[dict[str, Any]]:
        with (self.path / "frames.jsonl").open("r", encoding="utf-8") as stream:
            for line in stream:
                yield json.loads(line)

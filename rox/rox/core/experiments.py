from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4


@dataclass
class ExperimentRecord:
    goal: str
    configuration: dict[str, Any] = field(default_factory=dict)
    code_version: str | None = None
    model_version: str | None = None
    dataset_version: str | None = None
    simulator_version: str | None = None
    metrics: dict[str, float] = field(default_factory=dict)
    logs: list[str] = field(default_factory=list)
    artifacts: list[str] = field(default_factory=list)
    result: str | None = None
    conclusion: str | None = None
    id: str = field(default_factory=lambda: uuid4().hex)
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
    parent_id: str | None = None


class ExperimentStore:
    """Small, append-oriented local experiment store.

    Each experiment is a separate record so large project state is not packed
    into one mutable JSON document.
    """

    def __init__(self, project_root: Path):
        self.root = project_root.resolve() / ".rox" / "experiments"
        self.root.mkdir(parents=True, exist_ok=True)

    def save(self, experiment: ExperimentRecord) -> Path:
        path = self.root / f"{experiment.id}.json"
        path.write_text(
            json.dumps(asdict(experiment), indent=2, sort_keys=True),
            encoding="utf-8",
        )
        return path

    def load(self, experiment_id: str) -> ExperimentRecord:
        path = self.root / f"{experiment_id}.json"
        if not path.is_file():
            raise FileNotFoundError(f"Experiment does not exist: {experiment_id}")
        data = json.loads(path.read_text(encoding="utf-8"))
        return ExperimentRecord(**data)

    def compare(self, left_id: str, right_id: str) -> dict[str, Any]:
        left = self.load(left_id)
        right = self.load(right_id)
        metric_names = sorted(set(left.metrics) | set(right.metrics))
        metrics = {
            name: {
                "left": left.metrics.get(name),
                "right": right.metrics.get(name),
                "delta": (
                    right.metrics[name] - left.metrics[name]
                    if name in left.metrics and name in right.metrics
                    else None
                ),
            }
            for name in metric_names
        }
        return {
            "left": left.id,
            "right": right.id,
            "metrics": metrics,
            "configuration_changed": left.configuration != right.configuration,
            "code_version_changed": left.code_version != right.code_version,
            "model_version_changed": left.model_version != right.model_version,
            "dataset_version_changed": left.dataset_version != right.dataset_version,
            "simulator_version_changed": (
                left.simulator_version != right.simulator_version
            ),
        }

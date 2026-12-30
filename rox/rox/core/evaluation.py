from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

@dataclass(frozen=True)
class EvaluationCase:
    name: str
    objective: str
    expected_metrics: dict[str, float] = field(default_factory=dict)

@dataclass
class EvaluationRun:
    cases: list[EvaluationCase]
    measurements: dict[str, float]
    passed: bool
    id: str = field(default_factory=lambda: uuid4().hex)
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

class EvaluationEngine:
    def run(self,cases:list[EvaluationCase],measurements:dict[str,float]) -> EvaluationRun:
        # Missing measurements fail; no model-generated values are accepted.
        passed=all(
            name in measurements and isinstance(measurements[name],(int,float))
            and measurements[name] >= expected
            for case in cases for name,expected in case.expected_metrics.items()
        )
        return EvaluationRun(cases,dict(measurements),passed)

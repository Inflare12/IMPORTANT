from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Any

from rox.core.verification import ComparisonOperator, Requirement, VerificationEngine

@dataclass(frozen=True)
class RequirementSet:
    name: str
    requirements: tuple[Requirement, ...]

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "requirements": [
                {"metric": r.metric, "operator": r.operator.value, "expected": r.expected}
                for r in self.requirements
            ],
        }

class RequirementService:
    def verify(self, requirement_set: RequirementSet, measurements: dict[str, float]) -> dict[str, Any]:
        results = VerificationEngine.evaluate_all(list(requirement_set.requirements), measurements)
        return {
            "status": "VERIFIED" if all(r.verified for r in results) else "FAILED",
            "requirements": [
                {
                    "metric": r.requirement.metric,
                    "operator": r.requirement.operator.value,
                    "expected": r.requirement.expected,
                    "actual": r.measurement.actual if r.measurement else None,
                    "source": r.measurement.source if r.measurement else None,
                    "verified": r.verified,
                    "reason": r.reason,
                }
                for r in results
            ],
        }

    @staticmethod
    def parse(data: dict[str, Any]) -> RequirementSet:
        reqs = []
        for raw in data.get("requirements", []):
            reqs.append(Requirement(
                metric=str(raw["metric"]),
                operator=ComparisonOperator(str(raw["operator"])),
                expected=float(raw["expected"]),
            ))
        if not reqs:
            raise ValueError("At least one requirement is required.")
        return RequirementSet(str(data.get("name", "verification")), tuple(reqs))

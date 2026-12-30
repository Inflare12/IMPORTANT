from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from math import isclose
from typing import Any


class ComparisonOperator(str, Enum):
    GT = ">"
    GTE = ">="
    LT = "<"
    LTE = "<="
    EQ = "=="
    NEQ = "!="


@dataclass(frozen=True)
class Requirement:
    metric: str
    operator: ComparisonOperator
    expected: float


@dataclass(frozen=True)
class Measurement:
    metric: str
    actual: float
    source: str = ""


@dataclass(frozen=True)
class VerificationResult:
    verified: bool
    requirement: Requirement
    measurement: Measurement | None
    reason: str


class VerificationEngine:
    """Deterministic verification from measured values only."""

    @staticmethod
    def evaluate(
        requirement: Requirement, measurements: dict[str, float]
    ) -> VerificationResult:
        if requirement.metric not in measurements:
            return VerificationResult(
                False, requirement, None,
                f"No measurement exists for '{requirement.metric}'.",
            )

        actual = measurements[requirement.metric]
        if not isinstance(actual, (int, float)) or isinstance(actual, bool):
            return VerificationResult(
                False, requirement, None,
                f"Measurement for '{requirement.metric}' is not numeric.",
            )

        expected = requirement.expected
        op = requirement.operator
        if op is ComparisonOperator.GT:
            ok = actual > expected
        elif op is ComparisonOperator.GTE:
            ok = actual >= expected
        elif op is ComparisonOperator.LT:
            ok = actual < expected
        elif op is ComparisonOperator.LTE:
            ok = actual <= expected
        elif op is ComparisonOperator.EQ:
            ok = isclose(actual, expected, rel_tol=1e-9, abs_tol=1e-9)
        elif op is ComparisonOperator.NEQ:
            ok = not isclose(actual, expected, rel_tol=1e-9, abs_tol=1e-9)
        else:
            raise ValueError(f"Unsupported operator: {op}")

        measurement = Measurement(requirement.metric, float(actual))
        relation = f"{actual} {op.value} {expected}"
        return VerificationResult(
            ok,
            requirement,
            measurement,
            f"{'Verified' if ok else 'Failed'}: {relation}.",
        )

    @classmethod
    def evaluate_all(
        cls, requirements: list[Requirement], measurements: dict[str, float]
    ) -> list[VerificationResult]:
        return [cls.evaluate(requirement, measurements) for requirement in requirements]

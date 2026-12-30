from pathlib import Path
from threading import Event

from rox.core.agent import (
    AgentPlan,
    AgentRunStatus,
    AgentRuntime,
    PlanStep,
    ToolCall,
)
from rox.core.experiments import ExperimentRecord, ExperimentStore
from rox.core.permissions import PermissionLevel
from rox.core.state import MemoryEntry, ProjectState, ProjectStateStore
from rox.core.verification import (
    ComparisonOperator,
    Requirement,
    VerificationEngine,
)


def test_agent_runtime_executes_bounded_plan() -> None:
    calls: list[str] = []
    plan = AgentPlan(
        goal="inspect",
        steps=(
            PlanStep(
                "step-1",
                "inspect project",
                ToolCall("project.inspect"),
                PermissionLevel.READ_ONLY,
            ),
        ),
    )
    run = AgentRuntime().execute(
        plan,
        lambda name, args: calls.append(name) or {"ok": True},
        lambda permission: permission is PermissionLevel.READ_ONLY,
    )
    assert run.status is AgentRunStatus.COMPLETED
    assert run.completed_steps == 1
    assert calls == ["project.inspect"]


def test_agent_runtime_rejects_overlong_plan() -> None:
    step = PlanStep("s", "inspect", ToolCall("project.inspect"), PermissionLevel.READ_ONLY)
    plan = AgentPlan("too long", tuple(step for _ in range(3)))
    run = AgentRuntime(max_steps=2).execute(plan, lambda *_: None, lambda _: True)
    assert run.status is AgentRunStatus.FAILED
    assert "limit" in (run.error or "")


def test_agent_runtime_can_cancel_before_tool() -> None:
    cancel = Event()
    cancel.set()
    plan = AgentPlan("cancel", ())
    run = AgentRuntime().execute(plan, lambda *_: None, lambda _: True, cancel)
    assert run.status is AgentRunStatus.CANCELLED


def test_verification_uses_actual_measurement() -> None:
    requirement = Requirement("success_rate", ComparisonOperator.GTE, 0.9)
    result = VerificationEngine.evaluate(requirement, {"success_rate": 0.93})
    assert result.verified
    assert result.measurement is not None
    assert result.measurement.actual == 0.93


def test_verification_fails_without_measurement() -> None:
    requirement = Requirement("collision_rate", ComparisonOperator.LT, 0.02)
    result = VerificationEngine.evaluate(requirement, {})
    assert not result.verified
    assert result.measurement is None


def test_experiment_comparison_preserves_missing_metrics(tmp_path: Path) -> None:
    store = ExperimentStore(tmp_path)
    left = store.save(ExperimentRecord("baseline", metrics={"reward": 10.0}))
    right = store.save(ExperimentRecord("new", metrics={"reward": 12.0, "latency": 30.0}))
    comparison = store.compare(left.stem, right.stem)
    assert comparison["metrics"]["reward"]["delta"] == 2.0
    assert comparison["metrics"]["latency"]["delta"] is None


def test_project_state_and_memory_persist_separately(tmp_path: Path) -> None:
    store = ProjectStateStore(tmp_path)
    state = ProjectState(project={"name": "demo"}, robot={"joints": 2})
    store.save(state)
    store.add_memory(MemoryEntry("decision", "Use a bounded agent loop."))
    restored = store.load()
    assert restored.robot["joints"] == 2
    assert store.memory()[0].kind == "decision"

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from threading import Event
from time import monotonic
from typing import Any, Callable
from uuid import uuid4

from rox.core.permissions import PermissionLevel


class AgentRunStatus(str, Enum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass(frozen=True)
class ToolCall:
    tool: str
    arguments: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class PlanStep:
    id: str
    description: str
    call: ToolCall
    permission: PermissionLevel


@dataclass(frozen=True)
class AgentPlan:
    goal: str
    steps: tuple[PlanStep, ...]
    id: str = field(default_factory=lambda: uuid4().hex)


@dataclass
class AgentRun:
    plan: AgentPlan
    status: AgentRunStatus = AgentRunStatus.QUEUED
    completed_steps: int = 0
    results: list[Any] = field(default_factory=list)
    error: str | None = None


class AgentRuntime:
    """Bounded execution engine for structured plans.

    The model creates plans; this runtime enforces limits and delegates actual
    work to the application's already-authorized tool executor.
    """

    def __init__(self, max_steps: int = 20, timeout_seconds: float = 300.0):
        if max_steps < 1:
            raise ValueError("max_steps must be positive")
        if timeout_seconds <= 0:
            raise ValueError("timeout_seconds must be positive")
        self.max_steps = max_steps
        self.timeout_seconds = timeout_seconds

    def execute(
        self,
        plan: AgentPlan,
        execute_tool: Callable[[str, dict[str, Any]], Any],
        can_execute: Callable[[PermissionLevel], bool],
        cancel: Event | None = None,
    ) -> AgentRun:
        run = AgentRun(plan=plan, status=AgentRunStatus.RUNNING)
        started = monotonic()

        if cancel is not None and cancel.is_set():
            run.status = AgentRunStatus.CANCELLED
            return run

        if len(plan.steps) > self.max_steps:
            run.status = AgentRunStatus.FAILED
            run.error = f"Plan has {len(plan.steps)} steps; limit is {self.max_steps}."
            return run

        try:
            for step in plan.steps:
                if cancel is not None and cancel.is_set():
                    run.status = AgentRunStatus.CANCELLED
                    return run
                if monotonic() - started > self.timeout_seconds:
                    run.status = AgentRunStatus.FAILED
                    run.error = "Agent execution timed out."
                    return run
                if not can_execute(step.permission):
                    run.status = AgentRunStatus.FAILED
                    run.error = (
                        f"Permission denied for step {step.id}: "
                        f"{step.permission.value}."
                    )
                    return run

                result = execute_tool(step.call.tool, step.call.arguments)
                run.results.append(result)
                run.completed_steps += 1

            run.status = AgentRunStatus.COMPLETED
            return run
        except Exception as exc:
            run.status = AgentRunStatus.FAILED
            run.error = str(exc)
            return run


def parse_plan(
    data: dict[str, Any],
    allowed_tools: dict[str, PermissionLevel],
    max_steps: int = 20,
) -> AgentPlan:
    """Turn model JSON into a trusted domain plan.

    Model-supplied permissions are ignored. The local tool registry is
    authoritative for both tool existence and permission level.
    """
    if not isinstance(data, dict):
        raise ValueError("Agent plan must be a JSON object.")
    goal = str(data.get("goal", "")).strip()
    raw_steps = data.get("steps")
    if not goal:
        raise ValueError("Agent plan is missing a goal.")
    if not isinstance(raw_steps, list) or not raw_steps:
        raise ValueError("Agent plan steps must be a non-empty array.")
    if len(raw_steps) > max_steps:
        raise ValueError(f"Agent plan exceeds the {max_steps}-step limit.")

    steps: list[PlanStep] = []
    for index, raw in enumerate(raw_steps, start=1):
        if not isinstance(raw, dict):
            raise ValueError(f"Plan step {index} must be an object.")
        tool_name = str(raw.get("tool", "")).strip()
        if tool_name not in allowed_tools:
            raise ValueError(
                f"Model requested an unregistered tool: {tool_name or '<empty>'}."
            )
        arguments = raw.get("arguments", {})
        if not isinstance(arguments, dict):
            raise ValueError(f"Arguments for step {index} must be an object.")
        description = str(raw.get("description", tool_name)).strip() or tool_name
        steps.append(
            PlanStep(
                id=f"step-{index}",
                description=description,
                call=ToolCall(tool_name, arguments),
                permission=allowed_tools[tool_name],
            )
        )
    return AgentPlan(goal=goal, steps=tuple(steps))

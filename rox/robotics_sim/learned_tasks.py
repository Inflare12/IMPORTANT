"""Explicit learned-policy task routing for the simulator assistant.

When enabled, physical tasks are dispatched only to named trained checkpoints.
Missing checkpoints and unsupported tasks fail closed; there is no scripted fallback.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any


def execute_learned_plan(plan: dict[str, Any], coordinator, policy_dir: Path) -> dict[str, Any]:
    """Execute a validated plan using task-specific PPO checkpoints."""
    from .policy import run_policy

    policy_dir = Path(policy_dir).expanduser().resolve()
    checkpoint_for = {
        "navigate": ("navigate.zip", "navigate"),
        "pick": ("grasp.zip", "grasp"),
        "place": ("place.zip", "place"),
    }

    def run_task(task: str) -> dict[str, Any]:
        if task in {"cameras", "inspect", "scene"}:
            return coordinator.run(task)
        if task == "pick":
            results = []
            for filename, policy_task in (("grasp.zip", "grasp"), ("lift.zip", "lift")):
                checkpoint = policy_dir / filename
                if not checkpoint.is_file():
                    return {"success": False, "reason": f"Required learned checkpoint missing: {checkpoint}"}
                result = run_policy(coordinator, checkpoint, policy_task)
                results.append({"task": policy_task, **result})
                if not result.get("success"):
                    return {"success": False, "reason": f"Learned {policy_task} policy failed.", "steps": results}
            return {"success": True, "reason": "Learned grasp and lift policies both reported verified success.",
                    "steps": results}
        if task not in checkpoint_for:
            return {"success": False, "reason": f"No learned-policy deployment is implemented for '{task}'. No scripted fallback was run."}
        filename, policy_task = checkpoint_for[task]
        checkpoint = policy_dir / filename
        if not checkpoint.is_file():
            return {"success": False, "reason": f"Required learned checkpoint missing: {checkpoint}"}
        return run_policy(coordinator, checkpoint, policy_task)

    task = plan.get("task")
    if task == "sequence":
        steps = plan.get("steps")
        if not isinstance(steps, list) or not 1 <= len(steps) <= 4:
            return {"success": False, "reason": "Invalid learned-policy sequence."}
        results = []
        for step in steps:
            if not isinstance(step, str):
                return {"success": False, "reason": "Invalid learned-policy sequence step."}
            result = run_task(step)
            results.append({"task": step, **result})
            if not result.get("success"):
                return {"success": False, "reason": f"Learned task '{step}' failed; sequence stopped.",
                        "steps": results}
        return {"success": True, "reason": "All learned-policy sequence steps reported verified success.",
                "steps": results}
    if not isinstance(task, str):
        return {"success": False, "reason": "Invalid learned-policy task."}
    return run_task(task)

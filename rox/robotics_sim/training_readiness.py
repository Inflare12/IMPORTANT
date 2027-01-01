"""Fail-closed checks for the ROX training/deployment observation contract."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class ReadinessReport:
    ready: bool
    blockers: tuple[str, ...]


def audit_training_sources(root: Path) -> ReadinessReport:
    """Reject training while the Godot agent exposes privileged state or lacks cameras."""
    robotics = root / "rox" / "robotics_sim"
    agent = (robotics / "agent.gd").read_text(encoding="utf-8")
    world = (robotics / "world.gd").read_text(encoding="utf-8")
    training_scene = (robotics / "training.tscn").read_text(encoding="utf-8")
    blockers: list[str] = []

    if "world.target.global_position" in agent and "func get_obs()" in agent:
        blockers.append("Training observations read the target's privileged simulator position.")
    if "robot.effectors[\"lower\"].global_position" in agent and "func get_obs()" in agent:
        blockers.append("Training observations read simulator effector coordinates instead of the deployment sensor contract.")
    if "if not training and DisplayServer.get_name() != \"headless\"" in world:
        blockers.append("Training mode does not create camera viewports.")
    if "training = true" not in training_scene:
        blockers.append("The training scene no longer declares its expected training mode; review the scene contract.")

    return ReadinessReport(not blockers, tuple(blockers))

from pathlib import Path

import pytest

from rox.core.agent import parse_plan
from rox.core.permissions import PermissionLevel
from rox.core.orchestrator import Orchestrator


def test_parse_plan_uses_registry_permission() -> None:
    plan = parse_plan(
        {
            "goal": "inspect",
            "steps": [
                {
                    "description": "read file",
                    "tool": "project.read_file",
                    "arguments": {"relative_path": "robot.gd"},
                    "permission": "high_risk",
                }
            ],
        },
        {"project.read_file": PermissionLevel.READ_ONLY},
    )
    assert plan.steps[0].permission is PermissionLevel.READ_ONLY


def test_parse_plan_rejects_unknown_tool() -> None:
    with pytest.raises(ValueError, match="unregistered tool"):
        parse_plan(
            {"goal": "bad", "steps": [{"tool": "shell.exec", "arguments": {}}]},
            {"project.inspect": PermissionLevel.READ_ONLY},
        )


def test_parse_plan_rejects_too_many_steps() -> None:
    with pytest.raises(ValueError, match="exceeds"):
        parse_plan(
            {
                "goal": "too long",
                "steps": [{"tool": "project.inspect", "arguments": {}}] * 3,
            },
            {"project.inspect": PermissionLevel.READ_ONLY},
            max_steps=2,
        )


def test_structured_tool_argument_validation(tmp_path: Path) -> None:
    orchestrator = Orchestrator(tmp_path)
    with pytest.raises(ValueError, match="requires argument"):
        orchestrator._run_registered_tool("project.read_file", {})


def test_write_audit_redacts_content(tmp_path: Path) -> None:
    orchestrator = Orchestrator(tmp_path)
    orchestrator.permissions.set_level(PermissionLevel.MODIFY)
    result = orchestrator._run_registered_tool(
        "project.write_file",
        {"relative_path": "robot.gd", "content": "SECRET_TEST_CONTENT"},
    )
    assert result.name == "robot.gd"
    assert orchestrator.events[-1].type == "project.file_written"
    assert all("SECRET_TEST_CONTENT" not in str(event.payload) for event in orchestrator.events)

from pathlib import Path

import pytest

from rox.core.orchestrator import Orchestrator
from rox.core.permissions import PermissionLevel, PermissionManager


def test_project_status(tmp_path: Path) -> None:
    result = Orchestrator(tmp_path).handle("status")
    assert "Exists: True" in result
    assert "Files: 0" in result


def test_inspect_empty_project(tmp_path: Path) -> None:
    result = Orchestrator(tmp_path).handle("inspect")
    assert "(empty)" in result


def test_permission_levels() -> None:
    permissions = PermissionManager()
    assert permissions.can(PermissionLevel.READ_ONLY)
    assert not permissions.can(PermissionLevel.MODIFY)
    assert not permissions.can(PermissionLevel.EXECUTE)
    permissions.set_level(PermissionLevel.EXECUTE)
    assert permissions.can(PermissionLevel.MODIFY)
    assert permissions.can(PermissionLevel.EXECUTE)


def test_orchestrator_has_no_adapter_for_unknown_project(tmp_path: Path) -> None:
    orchestrator = Orchestrator(tmp_path)
    assert orchestrator.adapter is None


def test_orchestrator_detects_godot_project(tmp_path: Path) -> None:
    (tmp_path / "project.godot").write_text("config_version=5\n", encoding="utf-8")
    orchestrator = Orchestrator(tmp_path)
    assert orchestrator.adapter is not None
    assert orchestrator.adapter.name == "godot"


def test_inspect_records_shared_event(tmp_path: Path) -> None:
    orchestrator = Orchestrator(tmp_path)
    orchestrator.handle("inspect")
    assert orchestrator.events[-1].type == "user.intent"


def test_safe_read(tmp_path: Path) -> None:
    (tmp_path / "robot.gd").write_text("extends Node\n", encoding="utf-8")
    result = Orchestrator(tmp_path).handle("read robot.gd")
    assert "extends Node" in result


def test_path_escape_is_rejected(tmp_path: Path) -> None:
    orchestrator = Orchestrator(tmp_path)
    result = orchestrator.handle("read ../secret.txt")
    assert "escapes the selected project" in result


def test_start_requires_execute_permission(tmp_path: Path) -> None:
    (tmp_path / "project.godot").write_text("config_version=5\n", encoding="utf-8")
    orchestrator = Orchestrator(tmp_path)
    result = orchestrator.handle("start godot")
    assert "Approval required" in result
    assert orchestrator.state.value == "waiting_for_approval"


def test_write_tool_is_registered_as_modify(tmp_path: Path) -> None:
    orchestrator = Orchestrator(tmp_path)
    tool = orchestrator.tools.get("project.write_file")
    assert tool is not None
    assert tool.permission == PermissionLevel.MODIFY

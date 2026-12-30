from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable

from rox.core.permissions import PermissionLevel


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    permission: PermissionLevel
    handler: Callable[..., Any]
    input_schema: dict[str, Any] = field(default_factory=dict)
    timeout_seconds: float = 30.0
    audit_event: str | None = None


class ToolRegistry:
    """Registry for structured operations; handlers own the real execution."""

    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        if not tool.name or "." not in tool.name:
            raise ValueError("Tool names must use a namespaced form such as project.inspect.")
        if tool.timeout_seconds <= 0:
            raise ValueError("Tool timeout_seconds must be positive.")
        self._tools[tool.name] = tool

    def list(self) -> list[Tool]:
        return list(self._tools.values())

    def get(self, name: str) -> Tool | None:
        return self._tools.get(name)

    def require(self, name: str) -> Tool:
        tool = self.get(name)
        if tool is None:
            raise KeyError(f"Unknown ROX tool: {name}")
        return tool

    def permissions(self) -> dict[str, PermissionLevel]:
        return {tool.name: tool.permission for tool in self.list()}

    def validate_arguments(self, name: str, arguments: dict[str, Any]) -> None:
        tool = self.require(name)
        if not isinstance(arguments, dict):
            raise ValueError(f"Arguments for {name} must be an object.")
        for field_name in (tool.input_schema or {}).get("required", []):
            if field_name not in arguments:
                raise ValueError(f"Tool {name} requires argument '{field_name}'.")
        properties = (tool.input_schema or {}).get("properties", {})
        if properties:
            unknown = sorted(set(arguments) - set(properties))
            if unknown:
                raise ValueError(
                    f"Tool {name} received unsupported arguments: {', '.join(unknown)}."
                )

    def schemas(self) -> list[dict[str, Any]]:
        return [
            {
                "name": tool.name,
                "description": tool.description,
                "permission": tool.permission.value,
                "input_schema": tool.input_schema,
                "timeout_seconds": tool.timeout_seconds,
                "audit_event": tool.audit_event or f"tool.{tool.name}",
            }
            for tool in self.list()
        ]

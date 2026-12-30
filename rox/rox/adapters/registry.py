from __future__ import annotations

from typing import Any, Type
from pathlib import Path
from rox.adapters.base import SimulatorAdapter

class AdapterRegistry:
    def __init__(self) -> None:
        self._types: dict[str, Type[SimulatorAdapter]] = {}
        self._instances: dict[str, SimulatorAdapter] = {}

    def register(self, name: str, adapter_type: Type[SimulatorAdapter]) -> None:
        if not name.strip():
            raise ValueError("Adapter name is required.")
        self._types[name] = adapter_type

    def create(self, name: str, project_root: Path) -> SimulatorAdapter:
        if name not in self._types:
            raise KeyError(f"Unknown simulator adapter: {name}")
        adapter = self._types[name](project_root)
        self._instances[name] = adapter
        return adapter

    def names(self) -> tuple[str, ...]:
        return tuple(sorted(self._types))

    def get(self, name: str) -> SimulatorAdapter | None:
        return self._instances.get(name)

    def inspect(self) -> dict[str, Any]:
        return {name: type(adapter).__name__ for name, adapter in self._instances.items()}

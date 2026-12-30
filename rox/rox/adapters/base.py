from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any


@dataclass
class AdapterStatus:
    connected: bool
    name: str
    details: str = ""


class SimulatorAdapter(ABC):
    """Stable ROX interface over a simulator or robotics workspace."""

    name: str = "unknown"

    @abstractmethod
    def connect(self) -> AdapterStatus:
        raise NotImplementedError

    @abstractmethod
    def disconnect(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def inspect(self) -> dict[str, Any]:
        raise NotImplementedError

    @abstractmethod
    def reset(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def start(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def stop(self) -> None:
        raise NotImplementedError

    @abstractmethod
    def step(self) -> dict[str, Any]:
        raise NotImplementedError

    @abstractmethod
    def observe(self) -> dict[str, Any]:
        raise NotImplementedError

    @abstractmethod
    def state(self) -> dict[str, Any]:
        raise NotImplementedError

    @abstractmethod
    def metrics(self) -> dict[str, float]:
        raise NotImplementedError

    @abstractmethod
    def run_experiment(self, config: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError

    @abstractmethod
    def verify(self, requirements: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError

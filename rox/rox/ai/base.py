from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Iterator, TYPE_CHECKING

if TYPE_CHECKING:
    from rox.core.agent import AgentPlan
    from rox.core.context import ProjectContextSnapshot
    from rox.core.permissions import PermissionLevel


class LoxyDecision(str, Enum):
    SIMPLE = "simple"
    ESCALATE = "escalate"


@dataclass(frozen=True)
class LoxyTriage:
    decision: LoxyDecision
    reason: str


@dataclass(frozen=True)
class LoxyResult:
    text: str
    decision: LoxyDecision
    model: str
    context: ProjectContextSnapshot
    input_tokens: int | None = None
    output_tokens: int | None = None


@dataclass(frozen=True)
class AIRequest:
    task: str
    prompt: str
    model: str | None = None
    tools: tuple[dict[str, Any], ...] = ()
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class AIResponse:
    text: str
    model: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    tool_calls: tuple[dict[str, Any], ...] = ()


class AIProvider(ABC):
    """Provider-neutral AI contract used by the ROX agent."""

    name: str = "unknown"

    @abstractmethod
    def generate(self, request: AIRequest) -> AIResponse:
        raise NotImplementedError

    def stream(self, request: AIRequest) -> Iterator[str]:
        response = self.generate(request)
        yield response.text

    def tool_call(self, request: AIRequest) -> AIResponse:
        return self.generate(request)

    def structured_output(self, request: AIRequest, schema: dict[str, Any]) -> AIResponse:
        enriched = AIRequest(
            task=request.task,
            prompt=request.prompt,
            model=request.model,
            tools=request.tools,
            metadata={**request.metadata, "response_schema": schema},
        )
        return self.generate(enriched)

    def embeddings(self, texts: list[str]) -> list[list[float]]:
        raise NotImplementedError(f"{self.name} does not provide embeddings.")


class LoxyClient(ABC):
    """Unified contract for ROX's project-aware LOXY service."""

    @property
    @abstractmethod
    def configured(self) -> bool:
        """Return True if the client has its required endpoint/model settings."""
        raise NotImplementedError

    @abstractmethod
    def triage(self, request: str, snapshot: ProjectContextSnapshot) -> LoxyTriage:
        """Classify the user intent as simple (direct answer) or escalate (agent plan)."""
        raise NotImplementedError

    @abstractmethod
    def respond(self, request: str, snapshot: ProjectContextSnapshot) -> LoxyResult:
        """Generate a direct text response for simple intents."""
        raise NotImplementedError

    @abstractmethod
    def plan(
        self,
        request: str,
        tool_schemas: list[dict[str, Any]],
        tool_permissions: dict[str, PermissionLevel],
        snapshot: ProjectContextSnapshot,
        max_steps: int = 12,
    ) -> tuple[AgentPlan, AIResponse, ProjectContextSnapshot]:
        """Generate a structured multi-step agent plan for escalated intents."""
        raise NotImplementedError

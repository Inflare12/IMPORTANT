from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Iterator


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

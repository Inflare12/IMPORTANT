from __future__ import annotations

import os
from dataclasses import dataclass
from enum import Enum
from typing import Any

from rox.ai.base import AIProvider, AIRequest, AIResponse


class AITask(str, Enum):
    FAST = "fast"
    REASONING = "reasoning"
    CODING = "coding"
    PROJECT_ANALYSIS = "project_analysis"
    LOCAL = "local"


@dataclass(frozen=True)
class ModelRoute:
    task: AITask
    provider: str
    model: str


class AIRouter:
    """Select a provider/model by task without embedding provider logic in ROX."""

    ENV_MODELS = {
        AITask.FAST: "ROX_LOXY_MODEL",
        AITask.PROJECT_ANALYSIS: "ROX_PROJECT_MODEL",
        AITask.REASONING: "ROX_REASONING_MODEL",
    }

    def __init__(self) -> None:
        self._providers: dict[str, AIProvider] = {}
        self._routes: dict[AITask, ModelRoute] = {}

    def register_provider(self, provider: AIProvider) -> None:
        self._providers[provider.name] = provider

    def set_route(self, task: AITask, provider: str, model: str) -> None:
        if provider not in self._providers:
            raise KeyError(f"AI provider is not registered: {provider}")
        if not model.strip():
            raise ValueError("AI route model cannot be empty.")
        self._routes[task] = ModelRoute(task, provider, model)

    def route(self, task: AITask) -> ModelRoute:
        route = self._routes.get(task)
        if route is None:
            raise RuntimeError(f"No AI route configured for task: {task.value}")
        return route

    def generate(
        self,
        task: AITask,
        prompt: str,
        tools: tuple[dict[str, Any], ...] = (),
        metadata: dict[str, Any] | None = None,
    ) -> AIResponse:
        route = self.route(task)
        provider = self._providers[route.provider]
        return provider.generate(
            AIRequest(
                task=task.value,
                prompt=prompt,
                model=route.model,
                tools=tools,
                metadata=metadata or {},
            )
        )

    def configure_openai_defaults(self, provider_name: str = "openai") -> None:
        """Configure the standard Loxy/ROX model split from environment overrides."""
        defaults = {
            AITask.FAST: "gpt-6-luna",
            AITask.PROJECT_ANALYSIS: "gpt-6-luna",
            AITask.REASONING: "gpt-6-sol",
        }
        for task, default in defaults.items():
            model = os.getenv(self.ENV_MODELS.get(task, ""), default)
            self.set_route(task, provider_name, model)

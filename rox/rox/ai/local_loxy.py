from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from typing import Any, TYPE_CHECKING

from rox.ai.base import AIResponse, LoxyClient, LoxyDecision, LoxyResult, LoxyTriage
from rox.core.loxy import Loxy

if TYPE_CHECKING:
    from rox.core.agent import AgentPlan
    from rox.core.context import ProjectContextSnapshot
    from rox.core.permissions import PermissionLevel


class LocalLoxyClient(LoxyClient):
    """Run the deployed LOXY model through a local OpenAI-compatible endpoint.

    ROX owns the agent/runtime behavior; the model is an interchangeable
    deployment artifact. Training stays in Rox-AI and is deliberately not
    imported into the desktop application.
    """

    def __init__(self, base_url: str | None = None, timeout_seconds: float = 120.0) -> None:
        self.base_url = (
            base_url
            or os.getenv("ROX_LOXY_URL")
            or os.getenv("ROX_LOCAL_AI_URL", "http://127.0.0.1:11434/v1")
        ).rstrip("/")
        self.model = (
            os.getenv("ROX_LOXY_MODEL")
            or os.getenv("ROX_LOCAL_MODEL")
            or "qwen3:0.6b"
        )
        self.timeout_seconds = timeout_seconds

    @property
    def configured(self) -> bool:
        return bool(self.base_url) and bool(self.model)

    @property
    def deployment_name(self) -> str:
        return self.model

    def _system_prompt(self, extra: str = "") -> str:
        system = Loxy.SYSTEM.strip()
        if extra.strip():
            system += "\n\nAdditional ROX runtime instructions:\n" + extra.strip()
        return system

    def _chat(
        self,
        prompt: str,
        model: str | None = None,
        max_tokens: int = 700,
        instructions: str = "",
    ) -> AIResponse:
        payload = {
            "model": model or self.model,
            "messages": [
                {"role": "system", "content": self._system_prompt(instructions)},
                {"role": "user", "content": prompt},
            ],
            "stream": False,
            "options": {"temperature": 0.2},
            "max_tokens": max_tokens,
        }
        raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        request = urllib.request.Request(
            self.base_url + "/chat/completions",
            data=raw,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.URLError as exc:
            raise RuntimeError(
                f"LOXY is unavailable at {self.base_url}. Start the configured local model runtime "
                f"and make sure model '{self.model}' is installed."
            ) from exc
        choices = data.get("choices") or []
        if not choices:
            raise RuntimeError("LOXY returned no choices.")
        message = choices[0].get("message") or {}
        usage = data.get("usage") or {}
        return AIResponse(
            text=str(message.get("content", "")),
            model=str(data.get("model", model or self.model)),
            input_tokens=usage.get("prompt_tokens"),
            output_tokens=usage.get("completion_tokens"),
        )

    def triage(self, request: str, snapshot: ProjectContextSnapshot) -> LoxyTriage:
        prompt = (
            "Classify the request for the ROX agent. Return ONLY valid JSON with "
            '{"decision":"simple"|"escalate","reason":"brief reason"}. '
            "Escalate code changes, execution, simulator control, training, deployment, "
            "experiments, multi-step diagnosis, or consequential decisions.\n\n"
            f"Request:\n{request}\n\nProject context:\n{json.dumps(snapshot.to_dict(), indent=2)}"
        )
        response = self._chat(prompt, max_tokens=180)
        return Loxy._parse_triage(response)

    def respond(self, request: str, snapshot: ProjectContextSnapshot) -> LoxyResult:
        prompt = (
            f"USER REQUEST:\n{request}\n\nPROJECT CONTEXT:\n{snapshot.to_prompt()}\n\n"
            "Answer using only the supplied project evidence. Distinguish facts from inference. "
            "For actions not yet executed, describe what ROX should do next; never pretend it happened."
        )
        response = self._chat(prompt)
        return LoxyResult(
            text=response.text,
            decision=LoxyDecision.SIMPLE,
            model=response.model,
            context=snapshot,
            input_tokens=response.input_tokens,
            output_tokens=response.output_tokens,
        )

    def plan(
        self,
        request: str,
        tool_schemas: list[dict[str, Any]],
        tool_permissions: dict[str, PermissionLevel],
        snapshot: ProjectContextSnapshot,
        max_steps: int = 12,
    ) -> tuple[AgentPlan, AIResponse, ProjectContextSnapshot]:
        tool_lines = []
        for schema in tool_schemas:
            name = schema.get("name", "unknown")
            from rox.core.permissions import PermissionLevel
            permission = tool_permissions.get(name, PermissionLevel.READ_ONLY)
            tool_lines.append(
                f"- {name} [{permission.value}]: {schema.get('description', '')} "
                f"schema={json.dumps(schema.get('input_schema', {}), sort_keys=True)}"
            )
        prompt = (
            "Create an executable ROX agent plan. Return ONLY valid JSON with this shape: "
            '{"goal":"...","steps":[{"tool":"tool.name","arguments":{},"description":"..."}]} . '
            f"Use at most {max_steps} steps. Never invent tool names. Never invent permissions. "
            "Prefer read-only inspection before writes. For writes/execution include a later verification "
            "step when a registered verification or observation tool makes that possible.\n\n"
            f"Request:\n{request}\n\nProject context:\n{json.dumps(snapshot.to_dict(), indent=2)}\n\n"
            "Available tools:\n" + "\n".join(tool_lines)
        )
        response = self._chat(prompt, max_tokens=1200)
        match = re.search(r"\{.*\}", response.text, re.DOTALL)
        if not match:
            raise ValueError("LOXY did not return a JSON agent plan.")
        try:
            data = json.loads(match.group(0))
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid LOXY plan JSON: {exc}") from exc
        from rox.core.agent import parse_plan
        plan = parse_plan(data, tool_permissions, max_steps=max_steps)
        return plan, response, snapshot

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any

from rox.ai.base import AIResponse
from rox.core.agent import AgentPlan, parse_plan
from rox.core.context import ProjectContextSnapshot
from rox.core.loxy import LoxyDecision, LoxyTriage, LoxyResult
from rox.core.permissions import PermissionLevel


class CloudLoxyClient:
    """Client for the production ROX cloud Loxy service.

    No model is loaded or executed by this class. The desktop only sends
    bounded project context and receives Loxy/OpenAI results from the cloud.
    """

    def __init__(self, base_url: str | None = None, timeout_seconds: float = 60.0) -> None:
        # Public ROX cloud endpoint. This is a routing URL, not a secret.
        # An environment/config override is still supported for development and staging.
        self.base_url = (
            base_url
            or os.getenv("ROX_API_URL", "https://rox-website-inflare-s-projects.vercel.app")
        ).rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.disabled = os.getenv("ROX_DISABLE_CLOUD", "").strip().lower() in {"1", "true", "yes", "on"}

    @property
    def configured(self) -> bool:
        return bool(self.base_url) and not self.disabled

    def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        if self.disabled:
            raise RuntimeError("ROX cloud is disabled for this session.")
        if not self.base_url:
            raise RuntimeError("ROX cloud is not configured. Set ROX_API_URL.")
        raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base_url}/api/rox",
            data=raw,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "X-ROX-Client-Version": "1",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_seconds) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"ROX cloud HTTP {exc.code}: {detail[:1000]}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"ROX cloud connection failed: {exc.reason}") from exc
        if not isinstance(data, dict):
            raise RuntimeError("ROX cloud returned an invalid response.")
        if data.get("error"):
            raise RuntimeError(str(data.get("message") or data["error"]))
        return data

    def triage(self, request: str, snapshot: ProjectContextSnapshot) -> LoxyTriage:
        data = self._post({
            "operation": "triage",
            "request": request,
            "context": snapshot.to_dict(),
        })
        decision = LoxyDecision(str(data.get("decision", "escalate")))
        return LoxyTriage(decision, str(data.get("reason", "No reason provided.")))

    def respond(self, request: str, snapshot: ProjectContextSnapshot) -> LoxyResult:
        data = self._post({
            "operation": "respond",
            "request": request,
            "context": snapshot.to_dict(),
        })
        response = AIResponse(
            text=str(data.get("text", "")),
            model=str(data.get("model", "cloud")),
            input_tokens=data.get("input_tokens"),
            output_tokens=data.get("output_tokens"),
        )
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
        data = self._post({
            "operation": "plan",
            "request": request,
            "context": snapshot.to_dict(),
            "tools": tool_schemas,
            "max_steps": max_steps,
        })
        response = AIResponse(
            text=str(data.get("text", "")),
            model=str(data.get("model", "cloud")),
            input_tokens=data.get("input_tokens"),
            output_tokens=data.get("output_tokens"),
        )
        import re
        match = re.search(r"\{.*\}", response.text, re.DOTALL)
        if not match:
            raise ValueError("Cloud Loxy did not return a JSON agent plan.")
        try:
            data = json.loads(match.group(0))
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid Cloud Loxy plan JSON: {exc}") from exc
        plan = parse_plan(data, tool_permissions, max_steps=max_steps)
        return plan, response, snapshot

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any, TYPE_CHECKING

from rox.ai.base import AIResponse, LoxyClient, LoxyDecision, LoxyResult, LoxyTriage
from rox.ai.credentials import CredentialStore
from rox.ai.escalation import SecondaryAIManager

if TYPE_CHECKING:
    from rox.core.agent import AgentPlan
    from rox.core.context import ProjectContextSnapshot
    from rox.core.permissions import PermissionLevel


class CloudLoxyClient(LoxyClient):
    """Production LOXY client plus optional Loxy-first escalation to a user-selected AI."""

    DEFAULT_URL = "https://roxx-ai-inflare-s-projects.vercel.app"

    def __init__(self, base_url: str | None = None, api_key: str | None = None, timeout_seconds: float = 60.0) -> None:
        self.base_url = (base_url or os.getenv("ROX_API_URL", self.DEFAULT_URL)).rstrip("/")
        self.credentials = CredentialStore()
        self.api_key = api_key.strip() if api_key else self.credentials.get("ROX_API_KEY")
        self.timeout_seconds = timeout_seconds
        self.disabled = os.getenv("ROX_DISABLE_CLOUD", "").strip().lower() in {"1", "true", "yes", "on"}
        # LOXY is always the first-stage model. Heavy-model selection lives separately.
        self.model = "loxy"
        self.escalation = SecondaryAIManager()

    @property
    def configured(self) -> bool:
        return bool(self.base_url and (self.api_key or self.credentials.get("ROX_API_KEY"))) and not self.disabled

    @property
    def deployment_name(self) -> str:
        return "loxy"

    @property
    def secondary_profile(self):
        return self.escalation.profile

    def set_api_key(self, api_key: str) -> None:
        api_key = api_key.strip()
        self.api_key = api_key
        self.credentials.set("ROX_API_KEY", api_key)

    def set_model(self, model: str) -> None:
        # Kept for backwards compatibility with older UI code. LOXY itself cannot be replaced.
        if model.strip() and model.strip().lower() not in {"loxy", "cloud-loxy"}:
            raise ValueError("LOXY is the mandatory first-stage model. Select heavy models as a secondary model.")
        self.model = "loxy"

    def set_secondary_profile(self, profile_id: str) -> None:
        self.escalation.set_profile(profile_id)

    def set_secondary_key(self, provider: str, api_key: str) -> None:
        self.escalation.set_key(provider, api_key)

    def secondary_configured(self) -> bool:
        return self.escalation.configured()

    def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        if self.disabled:
            raise RuntimeError("ROX cloud is disabled for this session.")
        if not self.base_url:
            raise RuntimeError("ROX cloud is not configured. Set ROX_API_URL.")
        key = self.api_key or self.credentials.get("ROX_API_KEY")
        if not key:
            raise RuntimeError("ROX cloud is not authenticated. Set a ROX API key in AI Control.")
        self.api_key = key
        payload["model"] = "loxy"
        raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base_url}/api/rox",
            data=raw,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {key}",
                "X-ROX-Client-Version": "3",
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
        data = self._post({"operation": "triage", "request": request, "context": snapshot.to_dict()})
        decision = LoxyDecision(str(data.get("decision", "escalate")))
        return LoxyTriage(decision, str(data.get("reason", "No reason provided.")))

    def respond(self, request: str, snapshot: ProjectContextSnapshot) -> LoxyResult:
        data = self._post({"operation": "respond", "request": request, "context": snapshot.to_dict()})
        response = AIResponse(
            text=str(data.get("text", "")), model=str(data.get("model", "loxy")),
            input_tokens=data.get("input_tokens"), output_tokens=data.get("output_tokens")
        )
        return LoxyResult(text=response.text, decision=LoxyDecision.SIMPLE, model=response.model,
                          context=snapshot, input_tokens=response.input_tokens, output_tokens=response.output_tokens)

    def plan(self, request: str, tool_schemas: list[dict[str, Any]],
             tool_permissions: dict[str, PermissionLevel], snapshot: ProjectContextSnapshot,
             max_steps: int = 12) -> tuple[AgentPlan, AIResponse, ProjectContextSnapshot]:
        # LOXY has already made the triage decision. For intensive work, the user's
        # selected heavy model performs the deeper planning. Its provider key never
        # goes to Vercel LOXY.
        if self.secondary_configured():
            parsed, response = self.escalation.generate_plan(
                request,
                tool_schemas,
                snapshot.to_dict(),
                max_steps,
            )
            from rox.core.agent import parse_plan
            plan = parse_plan(parsed, tool_permissions, max_steps=max_steps)
            return plan, response, snapshot

        data = self._post({
            "operation": "plan", "request": request, "context": snapshot.to_dict(),
            "tools": tool_schemas, "max_steps": max_steps
        })
        response = AIResponse(
            text=str(data.get("text", "")), model=str(data.get("model", "loxy")),
            input_tokens=data.get("input_tokens"), output_tokens=data.get("output_tokens")
        )
        import re
        match = re.search(r"\{.*\}", response.text, re.DOTALL)
        if not match:
            raise ValueError("Cloud Loxy did not return a JSON agent plan and no heavy model is configured.")
        try:
            parsed = json.loads(match.group(0))
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid Cloud Loxy plan JSON: {exc}") from exc
        from rox.core.agent import parse_plan
        plan = parse_plan(parsed, tool_permissions, max_steps=max_steps)
        return plan, response, snapshot

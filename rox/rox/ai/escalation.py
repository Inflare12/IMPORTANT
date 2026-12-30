from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from typing import Any

from rox.ai.base import AIProvider, AIRequest, AIResponse
from rox.ai.credentials import CredentialStore
from rox.ai.secondary import build_secondary_providers


@dataclass(frozen=True)
class SecondaryProfile:
    id: str
    label: str
    provider: str
    model: str
    key_name: str


PROFILES = (
    SecondaryProfile("gateway-gemini", "Gemini Flash · AI Gateway", "gateway", "google/gemini-3.1-flash", "ROX_GATEWAY_API_KEY"),
    SecondaryProfile("gateway-claude", "Claude Sonnet · AI Gateway", "gateway", "anthropic/claude-sonnet-5", "ROX_GATEWAY_API_KEY"),
    SecondaryProfile("gateway-opus", "Claude Opus · AI Gateway", "gateway", "anthropic/claude-opus-5", "ROX_GATEWAY_API_KEY"),
    SecondaryProfile("gateway-gpt", "GPT Luna · AI Gateway", "gateway", "openai/gpt-6-luna", "ROX_GATEWAY_API_KEY"),
    SecondaryProfile("google-flash", "Gemini Flash · Direct", "google", "gemini-3.1-flash", "ROX_GOOGLE_API_KEY"),
    SecondaryProfile("anthropic-sonnet", "Claude Sonnet · Direct", "anthropic", "claude-sonnet-5", "ROX_ANTHROPIC_API_KEY"),
    SecondaryProfile("anthropic-opus", "Claude Opus · Direct", "anthropic", "claude-opus-5", "ROX_ANTHROPIC_API_KEY"),
    SecondaryProfile("openai-luna", "GPT Luna · Direct", "openai", "gpt-6-luna", "ROX_OPENAI_API_KEY"),
)


class SecondaryAIManager:
    """Owns the user's heavy-work model choice; credentials stay outside the project."""

    def __init__(self) -> None:
        self.credentials = CredentialStore()
        self.providers: dict[str, AIProvider] = build_secondary_providers()
        self.profile_id = os.getenv("ROX_SECONDARY_PROFILE", "gateway-gemini").strip() or "gateway-gemini"

    @property
    def profile(self) -> SecondaryProfile:
        for profile in PROFILES:
            if profile.id == self.profile_id:
                return profile
        return PROFILES[0]

    def set_profile(self, profile_id: str) -> SecondaryProfile:
        if not any(p.id == profile_id for p in PROFILES):
            raise ValueError(f"Unknown secondary AI profile: {profile_id}")
        self.profile_id = profile_id
        os.environ["ROX_SECONDARY_PROFILE"] = profile_id
        return self.profile

    def set_key(self, provider: str, key: str) -> None:
        mapping = {
            "gateway": "ROX_GATEWAY_API_KEY",
            "openai": "ROX_OPENAI_API_KEY",
            "anthropic": "ROX_ANTHROPIC_API_KEY",
            "google": "ROX_GOOGLE_API_KEY",
        }
        if provider not in mapping:
            raise ValueError(f"Unknown provider: {provider}")
        self.credentials.set(mapping[provider], key)

    def configured(self) -> bool:
        return bool(self.credentials.get(self.profile.key_name))

    def generate_plan(self, request: str, tools: list[dict[str, Any]], context: dict[str, Any], max_steps: int) -> tuple[dict[str, Any], AIResponse]:
        profile = self.profile
        provider = self.providers[profile.provider]
        if not provider.configured:
            raise RuntimeError(f"Selected heavy model is not configured: {profile.label}")
        prompt = self._plan_prompt(request, tools, context, max_steps)
        response = provider.generate(AIRequest(
            task="robotics_agent_plan",
            prompt=prompt,
            model=profile.model,
            metadata={
                "temperature": 0.1,
                "max_tokens": max(2048, max_steps * 512),
                "instructions": "Return ONLY one valid JSON object. Never invent tools. Use only the supplied tool names and argument schemas.",
            },
        ))
        match = re.search(r"\{.*\}", response.text, re.DOTALL)
        if not match:
            raise ValueError(f"{profile.label} did not return a JSON agent plan.")
        try:
            parsed = json.loads(match.group(0))
        except json.JSONDecodeError as exc:
            raise ValueError(f"{profile.label} returned invalid plan JSON: {exc}") from exc
        if not isinstance(parsed, dict):
            raise ValueError("Heavy model plan must be a JSON object.")
        return parsed, response

    @staticmethod
    def _plan_prompt(request: str, tools: list[dict[str, Any]], context: dict[str, Any], max_steps: int) -> str:
        return (
            "You are the senior reasoning model inside ROX, an AI robotics engineering workspace.\n"
            "LOXY has already triaged this request as requiring deeper reasoning.\n"
            "Produce a safe, deterministic agent plan for ROX to execute.\n\n"
            f"USER REQUEST:\n{request}\n\n"
            f"PROJECT CONTEXT:\n{json.dumps(context, ensure_ascii=False, default=str)}\n\n"
            f"AVAILABLE TOOLS:\n{json.dumps(tools, ensure_ascii=False, default=str)}\n\n"
            f"MAX STEPS: {max_steps}\n\n"
            "JSON schema:\n"
            '{"goal":"...","steps":[{"id":"step-1","description":"...","permission":"read_only|modify|execute|high_risk",'
            '"call":{"tool":"exact.tool.name","arguments":{}}}]}\n'
            "Do not include markdown fences. Do not invent files, tools, APIs, simulator state, or permissions."
        )

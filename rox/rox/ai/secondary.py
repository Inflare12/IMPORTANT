from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any

from rox.ai.base import AIProvider, AIRequest, AIResponse
from rox.ai.credentials import CredentialStore


class OpenAICompatibleProvider(AIProvider):
    """Provider for OpenAI-compatible APIs, including Vercel AI Gateway."""

    def __init__(self, name: str, api_key_name: str, base_url: str, timeout_seconds: float = 90.0) -> None:
        self.name = name
        self.api_key_name = api_key_name
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.credentials = CredentialStore()

    @property
    def configured(self) -> bool:
        return bool(self.credentials.get(self.api_key_name))

    def generate(self, request: AIRequest) -> AIResponse:
        key = self.credentials.get(self.api_key_name)
        if not key:
            raise RuntimeError(f"{self.name} API key is not configured.")
        model = request.model or "gpt-6-luna"
        payload: dict[str, Any] = {
            "model": model,
            "messages": [{"role": "user", "content": request.prompt}],
            "temperature": request.metadata.get("temperature", 0.2),
        }
        if request.tools:
            payload["tools"] = list(request.tools)
        instructions = request.metadata.get("instructions")
        if instructions:
            payload["messages"].insert(0, {"role": "system", "content": str(instructions)})
        return self._request(key, payload, model)

    def _request(self, key: str, payload: dict[str, Any], model: str) -> AIResponse:
        req = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=json.dumps(payload, separators=(",", ":")).encode("utf-8"),
            method="POST",
            headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_seconds) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"{self.name} HTTP {exc.code}: {detail[:1000]}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"{self.name} connection failed: {exc.reason}") from exc
        choices = data.get("choices") or []
        if not choices:
            raise RuntimeError(f"{self.name} returned no choices.")
        message = choices[0].get("message") or {}
        text = message.get("content") or ""
        usage = data.get("usage") or {}
        return AIResponse(
            text=str(text),
            model=str(data.get("model") or model),
            input_tokens=usage.get("prompt_tokens"),
            output_tokens=usage.get("completion_tokens"),
            tool_calls=tuple(message.get("tool_calls") or ()),
        )


class AnthropicProvider(AIProvider):
    name = "anthropic"

    def __init__(self, timeout_seconds: float = 90.0) -> None:
        self.credentials = CredentialStore()
        self.timeout_seconds = timeout_seconds

    @property
    def configured(self) -> bool:
        return bool(self.credentials.get("ROX_ANTHROPIC_API_KEY"))

    def generate(self, request: AIRequest) -> AIResponse:
        key = self.credentials.get("ROX_ANTHROPIC_API_KEY")
        if not key:
            raise RuntimeError("Anthropic API key is not configured.")
        model = request.model or "claude-opus-5"
        payload: dict[str, Any] = {
            "model": model,
            "max_tokens": int(request.metadata.get("max_tokens", 4096)),
            "messages": [{"role": "user", "content": request.prompt}],
        }
        instructions = request.metadata.get("instructions")
        if instructions:
            payload["system"] = str(instructions)
        req = urllib.request.Request(
            "https://api.anthropic.com/v1/messages",
            data=json.dumps(payload, separators=(",", ":")).encode("utf-8"),
            method="POST",
            headers={
                "x-api-key": key,
                "anthropic-version": "2023-06-01",
                "content-type": "application/json",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_seconds) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Anthropic HTTP {exc.code}: {detail[:1000]}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"Anthropic connection failed: {exc.reason}") from exc
        text = "\n".join(str(item.get("text", "")) for item in data.get("content", []) if item.get("type") == "text").strip()
        usage = data.get("usage") or {}
        return AIResponse(text=text, model=str(data.get("model") or model), input_tokens=usage.get("input_tokens"), output_tokens=usage.get("output_tokens"))


class GeminiProvider(AIProvider):
    name = "google"

    def __init__(self, timeout_seconds: float = 90.0) -> None:
        self.credentials = CredentialStore()
        self.timeout_seconds = timeout_seconds

    @property
    def configured(self) -> bool:
        return bool(self.credentials.get("ROX_GOOGLE_API_KEY"))

    def generate(self, request: AIRequest) -> AIResponse:
        key = self.credentials.get("ROX_GOOGLE_API_KEY")
        if not key:
            raise RuntimeError("Google AI API key is not configured.")
        model = request.model or "gemini-3.1-flash"
        payload: dict[str, Any] = {"contents": [{"role": "user", "parts": [{"text": request.prompt}]}]}
        instructions = request.metadata.get("instructions")
        if instructions:
            payload["systemInstruction"] = {"parts": [{"text": str(instructions)}]}
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={urllib.parse.quote(key, safe='')}"
        req = urllib.request.Request(url, data=json.dumps(payload, separators=(",", ":")).encode("utf-8"), method="POST", headers={"content-type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_seconds) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"Google AI HTTP {exc.code}: {detail[:1000]}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"Google AI connection failed: {exc.reason}") from exc
        parts = []
        for candidate in data.get("candidates", []):
            for part in (candidate.get("content") or {}).get("parts", []):
                if isinstance(part.get("text"), str):
                    parts.append(part["text"])
        if not parts:
            raise RuntimeError("Google AI returned no text content.")
        usage = data.get("usageMetadata") or {}
        return AIResponse(text="\n".join(parts), model=model, input_tokens=usage.get("promptTokenCount"), output_tokens=usage.get("candidatesTokenCount"))


# urllib.parse is imported late to keep the module's public surface small.
import urllib.parse  # noqa: E402


def build_secondary_providers() -> dict[str, AIProvider]:
    gateway = OpenAICompatibleProvider("gateway", "ROX_GATEWAY_API_KEY", "https://ai-gateway.vercel.sh/v1")
    return {
        "gateway": gateway,
        "openai": OpenAICompatibleProvider("openai", "ROX_OPENAI_API_KEY", "https://api.openai.com/v1"),
        "anthropic": AnthropicProvider(),
        "google": GeminiProvider(),
    }

from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any

from rox.ai.base import AIProvider, AIRequest, AIResponse


class OpenAIResponsesProvider(AIProvider):
    """Dependency-free OpenAI Responses API provider."""

    name = "openai"

    def __init__(self, api_key: str | None = None, base_url: str = "https://api.openai.com/v1", timeout_seconds: float = 45.0) -> None:
        self.api_key = api_key or os.getenv("ROX_OPENAI_API_KEY") or os.getenv("OPENAI_API_KEY")
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds

    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    def generate(self, request: AIRequest) -> AIResponse:
        if not self.api_key:
            raise RuntimeError("OpenAI API is not configured. Set ROX_OPENAI_API_KEY or OPENAI_API_KEY.")

        payload: dict[str, Any] = {
            "model": request.model or os.getenv("ROX_DEFAULT_MODEL", "gpt-6-luna"),
            "input": [{"role": "user", "content": [{"type": "input_text", "text": request.prompt}]}],
            "store": False,
        }
        instructions = request.metadata.get("instructions")
        if instructions:
            payload["instructions"] = str(instructions)
        if request.tools:
            payload["tools"] = list(request.tools)

        req = urllib.request.Request(
            f"{self.base_url}/responses",
            data=json.dumps(payload).encode("utf-8"),
            method="POST",
            headers={"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=self.timeout_seconds) as response:
                data = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"OpenAI API HTTP {exc.code}: {detail[:1000]}") from exc
        except urllib.error.URLError as exc:
            raise RuntimeError(f"OpenAI API connection failed: {exc.reason}") from exc

        usage = data.get("usage") or {}
        return AIResponse(
            text=self._extract_text(data),
            model=str(data.get("model") or payload["model"]),
            input_tokens=usage.get("input_tokens"),
            output_tokens=usage.get("output_tokens"),
            tool_calls=tuple(self._extract_tool_calls(data)),
        )

    @staticmethod
    def _extract_text(data: dict[str, Any]) -> str:
        output_text = data.get("output_text")
        if isinstance(output_text, str):
            return output_text
        chunks: list[str] = []
        for item in data.get("output", []):
            for content in item.get("content", []):
                if content.get("type") == "output_text" and isinstance(content.get("text"), str):
                    chunks.append(content["text"])
        return "\n".join(chunks).strip()

    @staticmethod
    def _extract_tool_calls(data: dict[str, Any]) -> list[dict[str, Any]]:
        return [item for item in data.get("output", []) if item.get("type") in {"function_call", "computer_call"}]

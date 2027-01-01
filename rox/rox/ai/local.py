from __future__ import annotations

import json
import os
from urllib.request import Request, urlopen
from rox.ai.base import AIProvider, AIRequest, AIResponse


class LocalOpenAICompatibleProvider(AIProvider):
    """Generic local OpenAI-compatible provider; Ollama is the default backend."""

    name = "local"

    def __init__(self, base_url: str | None = None):
        self.base_url = (base_url or os.getenv("ROX_LOCAL_AI_URL", "http://127.0.0.1:11434/v1")).rstrip("/")
        self.default_model = os.getenv("ROX_LOCAL_MODEL", "qwen3:0.6b")

    @property
    def configured(self) -> bool:
        return bool(self.base_url)

    def generate(self, request: AIRequest) -> AIResponse:
        payload = {
            "model": request.model or self.default_model,
            "messages": [
                {"role": "system", "content": "Return exactly one valid JSON object. Do not use Markdown fences or add commentary."},
                {"role": "user", "content": request.prompt},
            ],
            "response_format": {"type": "json_object"},
            "stream": False,
        }
        raw = json.dumps(payload).encode()
        req = Request(
            self.base_url + "/chat/completions",
            data=raw,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urlopen(req, timeout=120) as response:
                data = json.loads(response.read().decode())
        except Exception as exc:
            raise RuntimeError(
                f"Local AI unavailable at {self.base_url}; start Ollama and pull {self.default_model}: {exc}"
            ) from exc
        choices = data.get("choices") or []
        if not choices:
            raise RuntimeError("Local AI returned no choices.")
        text = choices[0].get("message", {}).get("content", "")
        if not isinstance(text, str) or not text.strip():
            raise RuntimeError(
                f"Local AI model {request.model or self.default_model!r} returned empty content. "
                "Check the Ollama model and JSON-mode support."
            )
        usage = data.get("usage", {})
        return AIResponse(
            str(text),
            str(data.get("model", request.model or self.default_model)),
            usage.get("prompt_tokens"),
            usage.get("completion_tokens"),
        )

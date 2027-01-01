import io
import json

import pytest

from rox.ai.base import AIRequest
from rox.ai.local import LocalOpenAICompatibleProvider


class FakeResponse:
    def __init__(self, payload):
        self.payload = json.dumps(payload).encode()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self.payload


def test_local_provider_requests_json_and_returns_content(monkeypatch):
    captured = {}

    def fake_urlopen(request, timeout):
        captured["url"] = request.full_url
        captured["payload"] = json.loads(request.data)
        captured["timeout"] = timeout
        return FakeResponse({
            "model": "qwen2.5-coder:3b",
            "choices": [{"message": {"content": '{"task":"respond","reply":"Hello"}'}}],
            "usage": {},
        })

    monkeypatch.setattr("rox.ai.local.urlopen", fake_urlopen)
    provider = LocalOpenAICompatibleProvider()
    response = provider.generate(AIRequest(
        task="reasoning", prompt="Return a task.", model="qwen2.5-coder:3b"
    ))

    assert response.text == '{"task":"respond","reply":"Hello"}'
    assert captured["url"] == "http://127.0.0.1:11434/v1/chat/completions"
    assert captured["payload"]["response_format"] == {"type": "json_object"}
    assert captured["payload"]["stream"] is False


def test_local_provider_rejects_empty_content(monkeypatch):
    monkeypatch.setattr(
        "rox.ai.local.urlopen",
        lambda request, timeout: FakeResponse({
            "choices": [{"message": {"content": ""}}]
        }),
    )
    provider = LocalOpenAICompatibleProvider()
    with pytest.raises(RuntimeError, match="returned empty content"):
        provider.generate(AIRequest(task="reasoning", prompt="Return JSON."))

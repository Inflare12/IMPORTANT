from rox.ai.base import AIRequest
from rox.ai.openai import OpenAIResponsesProvider


def test_openai_provider_requires_runtime_key(monkeypatch) -> None:
    monkeypatch.delenv("ROX_OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    provider = OpenAIResponsesProvider()
    assert not provider.configured
    try:
        provider.generate(AIRequest(task="fast", prompt="hello"))
    except RuntimeError as exc:
        assert "API is not configured" in str(exc)
    else:
        raise AssertionError("Expected missing API key error")


def test_openai_provider_extracts_responses_text_and_usage() -> None:
    data = {
        "model": "gpt-6-luna",
        "output_text": "hello from Loxy",
        "usage": {"input_tokens": 12, "output_tokens": 7},
        "output": [{"type": "message", "content": [{"type": "output_text", "text": "hello from Loxy"}]}],
    }
    assert OpenAIResponsesProvider._extract_text(data) == "hello from Loxy"

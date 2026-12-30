from rox.ai.base import AIProvider, AIRequest, AIResponse
from rox.ai.router import AITask, AIRouter


class FakeProvider(AIProvider):
    name = "fake"

    def generate(self, request: AIRequest) -> AIResponse:
        return AIResponse("ok", request.model or "unknown", 1, 2)


def test_router_keeps_provider_logic_outside_agent() -> None:
    router = AIRouter()
    router.register_provider(FakeProvider())
    router.set_route(AITask.CODING, "fake", "coding-model")
    response = router.generate(AITask.CODING, "fix the controller")
    assert response.text == "ok"
    assert response.model == "coding-model"


def test_router_rejects_unconfigured_task() -> None:
    router = AIRouter()
    router.register_provider(FakeProvider())
    try:
        router.route(AITask.REASONING)
    except RuntimeError as exc:
        assert "No AI route configured" in str(exc)
    else:
        raise AssertionError("Expected missing route error")


def test_tool_registry_exports_structured_schema() -> None:
    from rox.core.permissions import PermissionLevel
    from rox.core.tools import Tool, ToolRegistry

    registry = ToolRegistry()
    registry.register(
        Tool(
            "project.inspect",
            "Inspect project",
            PermissionLevel.READ_ONLY,
            lambda: None,
            input_schema={"type": "object", "properties": {}},
        )
    )
    schema = registry.schemas()[0]
    assert schema["name"] == "project.inspect"
    assert schema["permission"] == "read_only"
    assert schema["input_schema"]["type"] == "object"

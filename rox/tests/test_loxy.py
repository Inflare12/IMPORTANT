from pathlib import Path

from rox.ai.base import AIProvider, AIRequest, AIResponse
from rox.ai.router import AITask, AIRouter
from rox.core.context import ContextBuilder
from rox.core.loxy import Loxy, LoxyDecision


class FakeProvider(AIProvider):
    name = "fake"

    def generate(self, request: AIRequest) -> AIResponse:
        if request.task == AITask.FAST.value:
            return AIResponse('{"decision":"simple","reason":"read-only question"}', request.model or "fast")
        return AIResponse("Loxy understood the project.", request.model or "model")


def make_router() -> AIRouter:
    router = AIRouter()
    router.register_provider(FakeProvider())
    router.set_route(AITask.FAST, "fake", "fast-model")
    router.set_route(AITask.PROJECT_ANALYSIS, "fake", "analysis-model")
    router.set_route(AITask.REASONING, "fake", "reasoning-model")
    return router


def test_context_builder_excludes_secrets_and_noise(tmp_path: Path) -> None:
    (tmp_path / "project.godot").write_text("config_version=5", encoding="utf-8")
    (tmp_path / ".env").write_text("SECRET=do-not-read", encoding="utf-8")
    (tmp_path / "robot.gd").write_text("extends Node", encoding="utf-8")
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "config").write_text("secret-ish", encoding="utf-8")
    snapshot = ContextBuilder(tmp_path).build()
    assert snapshot.simulator == "Godot"
    assert "project.godot" in snapshot.important_files
    assert ".env" not in snapshot.important_files
    assert ".git/config" not in snapshot.important_files


def test_loxy_routes_simple_questions_to_fast_context_model(tmp_path: Path) -> None:
    result = Loxy(ContextBuilder(tmp_path), make_router()).respond("What simulator is this project using?")
    assert result.decision is LoxyDecision.SIMPLE
    assert result.model == "analysis-model"


def test_loxy_deterministic_triage_escalates_consequential_work() -> None:
    triage = Loxy._deterministic_triage("modify the arm controller and run a test")
    assert triage.decision is LoxyDecision.ESCALATE

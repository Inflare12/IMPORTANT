from __future__ import annotations

import json

from rox.ai.escalation import PROFILES, SecondaryAIManager


def test_profiles_have_unique_ids_and_required_fields() -> None:
    ids = [profile.id for profile in PROFILES]
    assert len(ids) == len(set(ids))
    assert all(profile.provider and profile.model and profile.key_name for profile in PROFILES)


def test_plan_prompt_contains_bounded_tools_and_json_contract() -> None:
    prompt = SecondaryAIManager._plan_prompt(
        "Create a robot controller",
        [{"name": "project.write_file", "permission": "modify"}],
        {"root": "demo"},
        12,
    )
    assert "project.write_file" in prompt
    assert '"goal"' in prompt
    assert '"steps"' in prompt
    assert "MAX STEPS: 12" in prompt


def test_profile_switch_is_persisted_in_process(monkeypatch) -> None:
    monkeypatch.delenv("ROX_SECONDARY_PROFILE", raising=False)
    manager = SecondaryAIManager()
    selected = manager.set_profile("openai-luna")
    assert selected.id == "openai-luna"
    assert manager.profile.model == "gpt-6-luna"

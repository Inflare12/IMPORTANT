from __future__ import annotations

from types import SimpleNamespace

from rox.core.memory import MemoryStore
from scripts.rox_interactive import ROXInteractive


def make_agent(tmp_path):
    agent = object.__new__(ROXInteractive)
    agent.env = SimpleNamespace(_request=lambda method: {"state": {"base_position": [0, 0, 0]}})
    agent.memory = MemoryStore(tmp_path)
    messages = []
    agent.say = messages.append
    return agent, messages


def test_interactive_remember_command_persists_explicit_user_note(tmp_path):
    agent, messages = make_agent(tmp_path)
    agent.execute("remember that the blue target is called training target")
    assert "Saved that" in messages[-1]
    saved = agent.memory.search("blue target")
    assert len(saved) == 1
    assert saved[0].content == "the blue target is called training target"


def test_interactive_recall_command_reads_saved_notes(tmp_path):
    agent, messages = make_agent(tmp_path)
    agent.memory.add(__import__("rox.core.memory", fromlist=["MemoryItem"]).MemoryItem(
        kind="user_fact", content="ROX uses a green training target", source="test"
    ))
    agent.execute("what do you remember about training target")
    assert "green training target" in messages[-1]

from collections import deque
from types import SimpleNamespace

from .assistant import Planner


class FakeRouter:
    def __init__(self, response):
        self.response = response
        self.prompt = None

    def generate(self, _task, prompt):
        self.prompt = prompt
        return SimpleNamespace(text=self.response)


class FakeMemory:
    def search(self, *_args, **_kwargs):
        return []


def make_planner(response):
    planner = Planner.__new__(Planner)
    planner.memory = FakeMemory()
    planner.recent = deque(maxlen=6)
    planner.router = FakeRouter(response)
    return planner


def test_planner_routes_a_natural_pickup_paraphrase_to_pick():
    planner = make_planner('{"task":"pick"}')

    result = planner.plan("Could you get that red item for me?")

    assert result == {"task": "pick"}
    assert "natural paraphrases" in planner.router.prompt
    assert "CURRENT user request" in planner.router.prompt
    assert "historical" not in planner.router.prompt.lower()


def test_planner_keeps_observation_request_distinct_from_manipulation():
    planner = make_planner('{"task":"inspect"}')

    result = planner.plan("What objects can you see?")

    assert result == {"task": "inspect"}


def test_planner_does_not_supply_previous_task_memory_to_model():
    planner = make_planner('{"task":"pick"}')

    planner.plan("Please retrieve the block.")

    assert '"current_request": "Please retrieve the block."' in planner.router.prompt
    assert '"relevant_preferences_and_facts": []' in planner.router.prompt

def test_planner_includes_preferences_but_excludes_old_task_outcomes():
    class MixedMemory:
        def search(self, *_args, **_kwargs):
            return [
                SimpleNamespace(kind="preference", content="The user calls the red block a cube."),
                SimpleNamespace(kind="task", content="Previous pickup failed because safety was disarmed."),
                SimpleNamespace(kind="conversation", content="ROX previously inspected the block."),
            ]

    planner = Planner.__new__(Planner)
    planner.memory = MixedMemory()
    planner.recent = deque(maxlen=6)
    planner.router = FakeRouter('{"task":"pick"}')

    assert planner.plan("Get the red object.") == {"task": "pick"}
    assert "calls the red block a cube" in planner.router.prompt
    assert "previous pickup failed" not in planner.router.prompt
    assert "previously inspected" not in planner.router.prompt

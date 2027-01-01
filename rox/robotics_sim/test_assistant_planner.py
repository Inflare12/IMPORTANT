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
        raise AssertionError("Historical task outcomes must not drive current intent routing.")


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
    assert '"memories"' not in planner.router.prompt

from unittest.mock import Mock

from rox.robotics.llm_task_planner import OllamaTaskPlanner


def test_llm_plan_maps_natural_language_result_to_safe_axis_vector():
    planner = OllamaTaskPlanner()
    planner._request = Mock(return_value={
        "steps": [
            {"action": "move_forward", "seconds": 1.2},
            {"action": "turn_left", "seconds": 0.5},
        ]
    })
    task = planner.plan("Could you approach a little and then turn toward the left?")
    assert task is not None
    assert len(task.steps) == 2
    assert task.steps[0].action[0] == 1.0
    assert task.steps[0].seconds == 1.2
    assert task.steps[1].action[2] == -1.0


def test_llm_planner_rejects_unsupported_pickup_task():
    planner = OllamaTaskPlanner()
    planner._request = Mock(return_value={"steps": []})
    assert planner.plan("Pick up the red cup") is None


def test_llm_planner_rejects_unknown_action_and_extra_fields():
    planner = OllamaTaskPlanner()
    planner._request = Mock(return_value={
        "steps": [{"action": "fly", "seconds": 1.0}]
    })
    assert planner.plan("Fly across the room") is None
    planner._request = Mock(return_value={
        "steps": [{"action": "move_forward", "seconds": 1.0, "motor": "left"}]
    })
    assert planner.plan("Move forward") is None


def test_llm_planner_rejects_bad_durations_and_oversized_plans():
    planner = OllamaTaskPlanner()
    planner._request = Mock(return_value={
        "steps": [{"action": "move_forward", "seconds": 30.0}]
    })
    assert planner.plan("Move forward for a long time") is None
    planner._request = Mock(return_value={
        "steps": [{"action": "move_forward", "seconds": 0.5}] * 7
    })
    assert planner.plan("Do lots of movements") is None


def test_llm_planner_handles_model_unavailable():
    planner = OllamaTaskPlanner()
    planner._request = Mock(side_effect=OSError("offline"))
    assert planner.plan("Move ahead a little") is None



def test_llm_planner_receives_current_simulator_context():
    planner = OllamaTaskPlanner()
    planner._request = Mock(return_value={
        "steps": [{"action": "move_forward", "seconds": 0.5}]
    })
    context = {"state": {"base_position": [0.0, 0.0, 0.0]}, "metrics": {"steps": 0}}
    task = planner.plan("Move a little closer", context=context)
    assert task is not None
    planner._request.assert_called_once_with("Move a little closer", context=context)

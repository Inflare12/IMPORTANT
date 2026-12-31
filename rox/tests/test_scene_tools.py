from rox.robotics.scene_tools import GodotSceneTools
import pytest


def test_scene_observation_uses_ground_truth_provenance_and_validates_objects():
    expected = {
        "available": True,
        "source": "godot_simulator_ground_truth",
        "objects": [{
            "id": "training_target",
            "label": "training_target",
            "position_world_m": [0.1, 0.2, -0.3],
        }],
    }
    calls = []
    tools = GodotSceneTools(lambda method, params: calls.append((method, params)) or expected)
    assert tools.observe_scene() == expected
    assert calls == [("scene.observe", {})]


def test_scene_observation_rejects_missing_or_mislabelled_ground_truth():
    tools = GodotSceneTools(lambda _method, _params: {
        "available": True, "source": "camera_guess", "objects": []
    })
    with pytest.raises(RuntimeError, match="provenance"):
        tools.observe_scene()


def test_scene_observation_rejects_invalid_world_coordinates():
    tools = GodotSceneTools(lambda _method, _params: {
        "available": True,
        "source": "godot_simulator_ground_truth",
        "objects": [{"id": "x", "label": "ball", "position_world_m": [0.0, float("nan"), 1.0]}],
    })
    with pytest.raises(RuntimeError, match="world position"):
        tools.observe_scene()

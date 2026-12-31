import os
from pathlib import Path

import pytest

from rox.robotics.godot_env import GodotReachEnv
from rox.robotics.scene_tools import GodotSceneTools


def test_live_godot_scene_observation_is_explicit_ground_truth():
    binary = os.environ.get("ROX_GODOT_BIN")
    if not binary:
        pytest.skip("Godot executable is not configured.")
    project = Path(__file__).resolve().parents[1] / "Training"
    env = GodotReachEnv(project, godot_binary=binary, port=5137)
    try:
        scene = GodotSceneTools(env._request).observe_scene()
        assert scene["source"] == "godot_simulator_ground_truth"
        assert scene["scene"] == "ROXTraining"
        assert len(scene["objects"]) == 1
        target = scene["objects"][0]
        assert target["id"] == "training_target"
        assert target["graspable"] is False
        assert len(target["position_world_m"]) == 3
        assert all(isinstance(value, (int, float)) for value in target["position_world_m"])
        assert any("not RGB perception" in item for item in scene["limitations"])
    finally:
        env.close()

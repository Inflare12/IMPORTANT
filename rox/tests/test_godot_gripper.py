import os
from pathlib import Path

import pytest

from rox.robotics.godot_env import GodotReachEnv


def test_live_godot_gripper_grasp_and_release():
    binary = os.environ.get("ROX_GODOT_BIN")
    if not binary:
        pytest.skip("Godot executable is not configured.")
    project = Path(__file__).resolve().parents[1] / "Training"
    env = GodotReachEnv(project, godot_binary=binary, port=5138)
    try:
        env.reset(seed=7, options={"target_at_tool": True})
        closed = env.gripper_command("close")
        assert closed["verified"] is True
        assert closed["object_id"] == "training_target"
        scene = env._request("scene.observe")
        assert scene["objects"][0]["held_by_arm"] == scene["robot"]["active_arm"] if "active_arm" in scene["robot"] else scene["objects"][0]["held_by_arm"] >= 0
        opened = env.gripper_command("open")
        assert opened["released"] is True
        scene_after = env._request("scene.observe")
        assert scene_after["objects"][0]["held_by_arm"] == -1
    finally:
        env.close()

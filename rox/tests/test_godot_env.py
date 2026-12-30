import os
from pathlib import Path

import numpy as np
import pytest

gym = pytest.importorskip("gymnasium")

from rox.robotics.godot_env import GodotReachEnv


def test_godot_reach_observation_validation():
    observation = GodotReachEnv._observation({"observation": [0.1] * 26})
    assert observation.shape == (26,)
    assert observation.dtype == np.float32
    with pytest.raises(ValueError):
        GodotReachEnv._observation({"observation": [0, 1]})
    with pytest.raises(ValueError):
        GodotReachEnv._observation({"observation": [0, 0, 0, 0, float("nan")] + [0] * 21})


def test_godot_reach_action_validation_without_launching_process():
    env = object.__new__(GodotReachEnv)
    env._request = lambda method, params=None: {"accepted": True} if method == "robot.command" else {
        "observation": [0] * 26, "reward": 0.0, "terminated": False, "truncated": False
    }
    obs, reward, terminated, truncated, info = env.step(np.zeros(14, dtype=np.float32))
    assert obs.shape == (26,)
    assert reward == 0.0
    assert not terminated and not truncated
    with pytest.raises(ValueError):
        env.step(np.array([0.1], dtype=np.float32))


def test_godot_training_project_live_bridge():
    binary = os.environ.get("ROX_GODOT_BIN")
    if not binary:
        pytest.skip("Godot executable is not configured.")
    project = Path(__file__).resolve().parents[1] / "Training"
    env_a = GodotReachEnv(project, godot_binary=binary, port=5127)
    env_b = GodotReachEnv(project, godot_binary=binary, port=5128)
    try:
        obs_a, _ = env_a.reset(seed=11)
        obs_b, _ = env_b.reset(seed=11)
        assert np.allclose(obs_a, obs_b)
        assert obs_a.shape == (26,)
        assert obs_b.shape == (26,)
        next_obs, reward, terminated, truncated, info = env_a.step(np.zeros(14, dtype=np.float32))
        assert next_obs.shape == (26,)
        assert np.isfinite(reward)
        assert isinstance(terminated, bool)
        assert isinstance(truncated, bool)
        assert info["steps"] == 1
    finally:
        env_a.close()
        env_b.close()

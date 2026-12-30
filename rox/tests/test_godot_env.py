import numpy as np
import pytest

gym = pytest.importorskip("gymnasium")

from rox.robotics.godot_env import GodotReachEnv


def test_godot_reach_observation_validation():
    observation = GodotReachEnv._observation({"observation": [0, 0.1, -0.2, 0.3, 0.4]})
    assert observation.shape == (5,)
    assert observation.dtype == np.float32
    with pytest.raises(ValueError):
        GodotReachEnv._observation({"observation": [0, 1]})
    with pytest.raises(ValueError):
        GodotReachEnv._observation({"observation": [0, 0, 0, float("nan"), 0]})


def test_godot_reach_action_validation_without_launching_process():
    env = object.__new__(GodotReachEnv)
    env._request = lambda method, params=None: {"accepted": True} if method == "robot.command" else {
        "observation": [0, 0, 0, 0, 0], "reward": 0.0, "terminated": False, "truncated": False
    }
    obs, reward, terminated, truncated, info = env.step(np.array([0.2, -0.1], dtype=np.float32))
    assert obs.shape == (5,)
    assert reward == 0.0
    assert not terminated and not truncated
    with pytest.raises(ValueError):
        env.step(np.array([0.1], dtype=np.float32))

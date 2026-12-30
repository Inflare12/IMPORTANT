import os
from pathlib import Path

import numpy as np
import pytest

gym = pytest.importorskip("gymnasium")

from rox.robotics.contracts import JointLimit
from rox.robotics.controller import RobotController
from rox.robotics.godot_env import GodotReachEnv, _GodotCommandSink
from rox.robotics.runtime import RobotRuntime
from rox.robotics.leases import ControlLeaseManager
from rox.robotics.safety import SafetySupervisor


def test_godot_reach_observation_validation():
    observation = GodotReachEnv._observation({"observation": [0.1] * 30})
    assert observation.shape == (30,)
    assert observation.dtype == np.float32
    with pytest.raises(ValueError):
        GodotReachEnv._observation({"observation": [0, 1]})
    with pytest.raises(ValueError):
        GodotReachEnv._observation({"observation": [0, 0, 0, 0, float("nan")] + [0] * 25})


def test_godot_reach_action_validation_without_launching_process():
    env = object.__new__(GodotReachEnv)
    env._last_observation = None
    env._recorder = None
    env._request = lambda method, params=None: {"accepted": True} if method == "robot.command" else {
        "observation": [0] * 30, "reward": 0.0, "terminated": False, "truncated": False
    }
    sink = _GodotCommandSink(env._request)
    limits = {name: JointLimit(-1.0, 1.0) for name in sink.JOINT_NAMES}
    env.controller = RobotController(sink, SafetySupervisor(limits, max_base_component=1.0, max_yaw_component=1.0))
    clock = [0.0]
    env.runtime = RobotRuntime(env.controller, leases=ControlLeaseManager(clock=lambda: clock[0]))
    env.runtime.arm(operator_confirmed=True)
    env._lease = env.runtime.acquire_control("test", ttl_s=2.0)
    clock[0] = 3.0  # Simulate PPO startup taking longer than the initial lease.
    obs, reward, terminated, truncated, info = env.step(np.zeros(18, dtype=np.float32))
    assert env.runtime.leases.valid(env._lease.token)
    assert obs.shape == (30,)
    env.runtime.release_control(env._lease.token)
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
        assert obs_a.shape == (30,)
        assert obs_b.shape == (30,)
        next_obs, reward, terminated, truncated, info = env_a.step(np.zeros(18, dtype=np.float32))
        assert next_obs.shape == (30,)
        assert np.isfinite(reward)
        assert isinstance(terminated, bool)
        assert isinstance(truncated, bool)
        assert info["steps"] == 1
    finally:
        env_a.close()
        env_b.close()

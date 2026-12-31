import json
import os
import socket
import threading
import time
from pathlib import Path

import numpy as np
import pytest

gym = pytest.importorskip("gymnasium")

from rox.robotics.contracts import JointLimit
from rox.robotics.controller import RobotController
from rox.robotics.godot_env import GodotReachEnv, _GodotCommandSink
from rox.robotics.multimodal import CameraIntrinsics, estimate_camera_position
from rox.robotics.navigation import NavigationCommand
from rox.robotics.runtime import RobotRuntime
from rox.robotics.leases import ControlLeaseManager
from rox.robotics.safety import SafetySupervisor


def _minimal_png_header(width=640, height=480):
    # PNG signature + IHDR chunk header; enough for capture_frame boundary checks.
    return (
        b"\x89PNG\r\n\x1a\n"
        + (13).to_bytes(4, "big")
        + b"IHDR"
        + width.to_bytes(4, "big")
        + height.to_bytes(4, "big")
    )


def test_capture_frame_rejects_invalid_png_and_dimensions():
    env = object.__new__(GodotReachEnv)
    env._request = lambda method: {"png_base64": __import__("base64").b64encode(b"not png").decode("ascii")}
    with pytest.raises(RuntimeError, match="not a valid PNG"):
        env.capture_frame()

    env._request = lambda method: {"png_base64": __import__("base64").b64encode(_minimal_png_header(0, 480)).decode("ascii")}
    with pytest.raises(RuntimeError, match="invalid camera dimensions"):
        env.capture_frame()

    expected = _minimal_png_header()
    env._request = lambda method: {"png_base64": __import__("base64").b64encode(expected).decode("ascii")}
    assert env.capture_frame() == expected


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
    clock[0] = 3.0
    obs, reward, terminated, truncated, info = env.step(np.zeros(18, dtype=np.float32))
    assert env.runtime.leases.valid(env._lease.token)
    assert obs.shape == (30,)
    env.runtime.release_control(env._lease.token)
    assert reward == 0.0
    assert not terminated and not truncated
    with pytest.raises(ValueError):
        env.step(np.array([0.1], dtype=np.float32))


def test_navigation_mission_replans_and_stops_after_goal(monkeypatch):
    env = object.__new__(GodotReachEnv)
    scan_sequences = iter((10, 11, 12))
    env.read_scan = lambda: type("Scan", (), {"sequence": next(scan_sequences)})()
    first = NavigationCommand(0.4, -0.2, False, (0.4, -0.2), ((0.0, 0.0), (0.4, -0.2)))
    reached = NavigationCommand(0.0, 0.0, True, (0.4, -0.2), ((0.0, 0.0), (0.4, -0.2)))
    planned = iter((first, reached))
    env.plan_navigation_step = lambda grid, controller, goal: next(planned)
    sent_actions = []

    def fake_step(action):
        sent_actions.append(np.asarray(action).copy())
        return np.zeros(30, dtype=np.float32), 0.0, False, False, {"base_collision_blocked": False}

    env.step = fake_step
    result = env.navigate_to((0.4, -0.2), max_steps=4)
    assert result["status"] == "reached_goal"
    assert result["steps"] == 1
    assert len(sent_actions) == 2
    assert np.allclose(sent_actions[0][:3], [0.4, -0.2, 0.0])
    assert np.count_nonzero(sent_actions[-1]) == 0


def test_navigation_mission_rejects_invalid_limits_and_goal():
    env = object.__new__(GodotReachEnv)
    with pytest.raises(ValueError):
        env.navigate_to((0.0, 0.0), max_steps=0)
    with pytest.raises(ValueError):
        env.navigate_to((float("nan"), 0.0))


def test_godot_training_project_live_bridge():
    binary = os.environ.get("ROX_GODOT_BIN")
    if not binary:
        pytest.skip("Godot executable is not configured.")
    project = Path(__file__).resolve().parents[1] / "Training"
    # Camera capture requires an active renderer. Keep the second worker headless
    # to retain coverage of isolated simulation instances.
    env_a = GodotReachEnv(project, godot_binary=binary, port=5127, render_mode="human")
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
        assert info["base_collision_blocked"] is False
        camera_png = env_a.capture_frame()
        assert camera_png[:8] == b"\x89PNG\r\n\x1a\n"
        assert int.from_bytes(camera_png[16:20], "big") > 0
        assert int.from_bytes(camera_png[20:24], "big") > 0
        probe = env_a.capture_spatial_probe()
        assert probe["available"] is True
        assert probe["source"] == "godot_training_ground_truth"
        assert probe["depth_m"] > 0
        intrinsics = CameraIntrinsics(**probe["intrinsics"])
        estimate = estimate_camera_position(tuple(probe["pixel_center"]), float(probe["depth_m"]), intrinsics, depth_source=probe["source"])
        assert estimate is not None
        assert np.allclose(estimate.position_camera_m, probe["camera_position_m"], atol=0.03)

        env_a.reset(options={"target_at_tool": True})
        time.sleep(0.15)
        grasp = env_a.gripper_command("close")
        assert grasp["verified"] is True
        assert grasp["operation"] == "close"
        release = env_a.gripper_command("open")
        assert release["released"] is True
    finally:
        env_a.close()
        env_b.close()


def test_godot_bridge_reuses_one_tcp_connection_for_multiple_requests():
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)
    port = listener.getsockname()[1]
    accepted = []

    def serve():
        connection, _ = listener.accept()
        accepted.append(connection)
        with connection:
            reader = connection.makefile("rb")
            for expected_id, expected_method in ((1, "state"), (2, "metrics")):
                request = json.loads(reader.readline().decode("utf-8"))
                assert request["id"] == expected_id
                assert request["method"] == expected_method
                response = {
                    "version": 2,
                    "id": expected_id,
                    "ok": True,
                    "payload": {"method": expected_method},
                }
                connection.sendall((json.dumps(response) + "\n").encode("utf-8"))
            reader.close()
        listener.close()

    server = threading.Thread(target=serve, daemon=True)
    server.start()
    env = object.__new__(GodotReachEnv)
    env.port = port
    env._request_id = 0
    env._connection = None
    env._reader = None
    try:
        assert env._request("state") == {"method": "state"}
        assert env._request("metrics") == {"method": "metrics"}
        server.join(timeout=2)
        assert not server.is_alive()
        assert len(accepted) == 1
        assert env._connection is not None
    finally:
        env._drop_connection()
        if server.is_alive():
            listener.close()
            server.join(timeout=1)


def test_spatial_probe_validation_without_launching_godot():
    env = object.__new__(GodotReachEnv)
    env._request = lambda method, params=None: {
        "available": True, "source": "godot_training_ground_truth",
        "pixel_center": [320.0, 240.0], "depth_m": 2.0,
        "camera_position_m": [0.0, 0.0, 2.0],
        "intrinsics": {"fx": 500.0, "fy": 500.0, "cx": 320.0, "cy": 240.0},
        "image_size": [640, 480],
    }
    assert env.capture_spatial_probe()["depth_m"] == 2.0
    env._request = lambda method, params=None: {"available": True}
    with pytest.raises(RuntimeError):
        env.capture_spatial_probe()


def test_godot_training_environment_profiles_are_seeded_and_diverse():
    binary = os.environ.get("ROX_GODOT_BIN")
    if not binary:
        pytest.skip("Godot executable is not configured.")
    project = Path(__file__).resolve().parents[1] / "Training"
    env = GodotReachEnv(project, godot_binary=binary, port=5142)
    try:
        profiles = []
        observations = {}
        infos = {}
        for seed in range(10):
            observation, info = env.reset(seed=seed)
            profiles.append(info["environment_profile"])
            observations[seed] = observation.copy()
            infos[seed] = info
        assert len(set(profiles)) == 10
        assert profiles[0] == "empty_indoor"
        assert profiles[8] == "dynamic_obstacles"
        assert infos[0]["obstacle_count"] == 0
        assert infos[8]["obstacle_count"] > 0

        repeated, repeated_info = env.reset(seed=3)
        assert repeated_info["environment_profile"] == infos[3]["environment_profile"]
        assert np.allclose(repeated, observations[3])
    finally:
        env.close()


def test_dynamic_training_profile_moves_a_physics_obstacle():
    binary = os.environ.get("ROX_GODOT_BIN")
    if not binary:
        pytest.skip("Godot executable is not configured.")
    project = Path(__file__).resolve().parents[1] / "Training"
    env = GodotReachEnv(project, godot_binary=binary, port=5143)
    try:
        _, info = env.reset(seed=8)
        assert info["environment_profile"] == "dynamic_obstacles"
        before = env._request("state")["obstacle_positions_world_m"][0][0]
        time.sleep(0.25)
        after = env._request("state")["obstacle_positions_world_m"][0][0]
        assert abs(after - before) > 0.01
    finally:
        env.close()



def test_navigation_mission_stops_when_cancelled():
    env = object.__new__(GodotReachEnv)
    sent_actions = []
    env.step = lambda action: sent_actions.append(np.asarray(action).copy()) or (
        np.zeros(30, dtype=np.float32), 0.0, False, False, {}
    )
    class Cancelled:
        @staticmethod
        def is_set():
            return True

    result = env.navigate_to((1.0, 1.0), cancel_event=Cancelled())
    assert result["status"] == "cancelled"
    assert len(sent_actions) == 1
    assert np.count_nonzero(sent_actions[0]) == 0


def test_navigation_mission_stops_when_lidar_sequence_stalls():
    env = object.__new__(GodotReachEnv)
    env.read_scan = lambda: type("Scan", (), {"sequence": 7})()
    env.plan_navigation_step = lambda grid, controller, goal: NavigationCommand(
        0.2, 0.0, False, (0.2, 0.0), ((0.0, 0.0), (0.2, 0.0))
    )
    sent_actions = []
    env.step = lambda action: sent_actions.append(np.asarray(action).copy()) or (
        np.zeros(30, dtype=np.float32), 0.0, False, False, {}
    )
    result = env.navigate_to((1.0, 0.0), max_steps=3, scan_timeout_s=0.01)
    assert result["status"] == "sensor_stale"
    assert len(sent_actions) == 2
    assert np.count_nonzero(sent_actions[-1]) == 0

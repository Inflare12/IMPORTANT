"""Fail-closed checks for the ROX camera-grounded training/deployment contract."""
from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path


@dataclass(frozen=True)
class ReadinessReport:
    ready: bool
    blockers: tuple[str, ...]


def _function_source(source: str, name: str) -> str:
    marker = f"func {name}("
    start = source.find(marker)
    if start < 0:
        return ""
    end = source.find("\nfunc ", start + len(marker))
    return source[start:] if end < 0 else source[start:end]


def audit_training_sources(root: Path) -> ReadinessReport:
    """Check source-level sensor parity; runtime smoke-test evidence is still required."""
    robotics = root / "rox" / "robotics_sim"
    agent = (robotics / "agent.gd").read_text(encoding="utf-8")
    world = (robotics / "world.gd").read_text(encoding="utf-8")
    train = (robotics / "train.py").read_text(encoding="utf-8")
    policy = (robotics / "policy.py").read_text(encoding="utf-8")
    robot = (robotics / "robot.gd").read_text(encoding="utf-8")
    control = (robotics / "control.py").read_text(encoding="utf-8")
    observation = _function_source(agent, "get_obs")
    observation_space = _function_source(agent, "get_obs_space")
    action = _function_source(agent, "set_action")
    blockers: list[str] = []

    if "world.target.global_position" in observation or "world.target" in observation:
        blockers.append("Policy observations still expose privileged target simulator state.")
    if "POLICY_CAMERAS" not in agent or "_camera_policy_image(camera)" not in observation:
        blockers.append("Training policy observations do not include rendered camera pixels.")
    if "vision2d" not in observation_space or "POLICY_IMAGE_SIZE" not in observation_space:
        blockers.append("Training image observation spaces are not declared for the camera tensors.")
    if 'if DisplayServer.get_name() != "headless":' not in world:
        blockers.append("Godot does not create camera viewports in graphical training mode.")
    if world.count("SubViewport.UPDATE_ONCE") < 2:
        blockers.append("Training camera viewports are not configured for continuous rendering.")
    if '"--headless"' in train:
        blockers.append("Training launcher disables rendering, so camera observations cannot be produced.")
    if "coordinator.vision.policy_observation()" not in policy:
        blockers.append("Deployment policy does not consume the same three camera tensors.")
    if "build_policy_observation(state)" not in policy:
        blockers.append("Deployment policy does not use the shared 22-value proprioception contract.")
    if ("target_values[key] = targets[key]" not in robot
            or "incremental_target(targets[key], action[index]" not in policy):
        blockers.append("Deployment actions do not match the incremental PPO training action contract.")
    if 'for arm in ("right", "left", "lower")' not in policy:
        blockers.append("Deployment proprioception order does not match the constructed ROX joint order.")
    if "Task-masked diagnostic checkpoints cannot be deployed" not in policy:
        blockers.append("Deployment does not reject task-masked diagnostic checkpoints.")
    if any(name in control for name in ("def _hold(", "def _pick(", "def _place(")):
        blockers.append("Legacy scripted movement helpers remain in the assistant control layer.")
    if ("if focused" in action or "base_active" in action
            or 'task in ["navigate", "mobile", "align"]' in action):
        blockers.append("Policy action outputs are still masked by task-specific movement rules.")
    if ("steering_pivot_x[axle_id] = pivot_pose.origin.x" not in robot
            or "contact_velocity.dot(rolling_direction)" not in robot
            or 'connect_joint("steer_" + axle_id, chassis, axle' not in robot):
        blockers.append("Four-wheel steering is not derived from the authored axle pivots and measured wheel geometry.")
    if "func base_motion_clear(forward: float, yaw: float)" not in robot:
        blockers.append("Base collision protection does not inspect combined translation and steering.")
    if "robot.base_motion_clear(forward_value, yaw_value)" not in world:
        blockers.append("Simulation command server does not apply swept-path protection to steering.")
    sim_tests = (robotics / "test_sim.py").read_text(encoding="utf-8")
    if ("test_authored_front_rear_steering_pivots_turn_in_requested_direction" not in sim_tests
            or "test_four_wheel_steering_uses_authored_pivot_geometry" not in sim_tests):
        blockers.append("Physical front/rear pivot steering direction tests are missing.")
    batch_scene = robotics / "training_batch.tscn"
    batch_environment = robotics / "training_environment.tscn"
    batch_script = robotics / "training_batch.gd"
    if not all(path.is_file() for path in (batch_scene, batch_environment, batch_script)):
        blockers.append("Single-window multi-ROX batch scene files are incomplete.")
    if "training_batch.tscn" not in train or "self.envs[0].num_envs != count" not in train:
        blockers.append("Python training launcher does not verify all agents through one Godot process.")

    smoke_path = robotics / "camera_training_smoke.json"
    if not smoke_path.is_file():
        blockers.append("Camera training smoke test has not been run and recorded on a real Godot renderer.")
    else:
        try:
            smoke = json.loads(smoke_path.read_text(encoding="utf-8"))
            cameras = smoke["camera_observations"]
            expected = {"top_vision2d", "middle_vision2d", "lower_vision2d"}
            required = expected | {"sb3_policy_forward_pass", "independent_action_probe"}
            agents = int(smoke.get("agents", 0))
            if (smoke.get("status") != "passed" or set(cameras) != required
                    or agents < 2 or smoke.get("single_godot_process") is not True):
                raise ValueError("missing successful multi-agent, single-process camera evidence")
            for name in expected:
                item = cameras[name]
                if item.get("shape") != [64, 64, 3] or item.get("dtype") != "uint8":
                    raise ValueError(f"invalid tensor metadata for {name}")
                if (float(item.get("pixel_std", 0)) < 1.0 or len(item.get("sha256", "")) != 64
                        or int(item.get("agents", 0)) != agents
                        or int(item.get("unique_agent_frames", 0)) < 2):
                    raise ValueError(f"invalid per-agent frame evidence for {name}")
            if len({cameras[name]["sha256"] for name in expected}) != 3:
                raise ValueError("camera streams are not independently rendered")
            policy_check = cameras.get("sb3_policy_forward_pass", {})
            if (policy_check.get("status") != "passed"
                    or policy_check.get("action_shape") != [agents, 20]
                    or policy_check.get("agents") != agents
                    or policy_check.get("action_finite") is not True
                    or policy_check.get("environment_step") != "passed"):
                raise ValueError("SB3 visual-policy forward pass and environment action step are not verified")
            probe = cameras.get("independent_action_probe", {})
            if (probe.get("status") != "passed" or probe.get("agents") != agents
                    or probe.get("responsive_agents") != agents
                    or probe.get("unique_action_rows") != agents
                    or int(probe.get("unique_state_delta_count", 0)) < 2):
                raise ValueError("Independent per-ROX action and state-response evidence is missing or invalid")
        except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
            blockers.append(f"Camera smoke evidence is invalid: {exc}")

    return ReadinessReport(not blockers, tuple(blockers))

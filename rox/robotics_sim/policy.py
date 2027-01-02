"""Run a learned Godot RL Agents PPO checkpoint through the safety motion gate."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np

from .control import joint_limits


def bounded_target(limit, action):
    value = limit.minimum + (float(action) + 1.0) * 0.5 * (limit.maximum - limit.minimum)
    return max(limit.minimum, min(limit.maximum, value))


def chassis_local_target(world_position, chassis_position, chassis_basis):
    """Convert a world-space camera estimate to the chassis frame used in training."""
    basis_columns = np.asarray(chassis_basis, dtype=np.float64)
    if basis_columns.shape != (3, 3):
        raise ValueError("Chassis basis must contain three 3D basis columns.")
    if not np.all(np.isfinite(basis_columns)):
        raise ValueError("Chassis basis contains non-finite values.")
    if not np.allclose(basis_columns.T @ basis_columns, np.eye(3), atol=2e-2):
        raise ValueError("Chassis basis must be orthonormal.")
    delta = np.asarray(world_position, dtype=np.float64) - np.asarray(chassis_position, dtype=np.float64)
    if delta.shape != (3,) or not np.all(np.isfinite(delta)):
        raise ValueError("Target and chassis positions must be finite 3D vectors.")
    return basis_columns.T @ delta



OBSERVATION_JOINT_ORDER = ["torso"] + [
    # agent.gd appends proprioception by robot.joints insertion order;
    # robot.gd constructs the right arm before the left arm.
    f"{arm}_{joint}"
    for arm in ("right", "left", "lower")
    for joint in ("yaw", "shoulder", "elbow", "wrist", "grip1", "grip2")
]

ACTION_JOINT_ORDER = [
    f"{arm}_{joint}"
    for arm in ("left", "right", "lower")
    for joint in ("yaw", "shoulder", "elbow", "wrist", "grip1", "grip2")
]


def incremental_target(current_target, action, limit, step=0.035):
    """Match agent.gd: PPO outputs are bounded target increments, not absolute poses."""
    current = float(current_target)
    command = float(action)
    if not np.isfinite(current) or not np.isfinite(command):
        raise ValueError("Joint target and policy action must be finite.")
    value = current + float(np.clip(command, -1.0, 1.0)) * float(step)
    return float(np.clip(value, limit.minimum, limit.maximum))


def build_policy_observation(state):
    """Build the 22-value proprioceptive vector paired with raw camera tensors."""
    tip = np.asarray(state["effectors"]["lower"], dtype=np.float64)
    if tip.shape != (3,) or not np.all(np.isfinite(tip)):
        raise ValueError("Lower-effector position must be a finite 3D vector.")
    values = [*np.clip(tip / [2, 3, 2], -1, 1)]
    for key in OBSERVATION_JOINT_ORDER:
        value = float(state["joints"][key])
        if not np.isfinite(value):
            raise ValueError(f"Joint observation {key} is non-finite.")
        values.append(float(np.clip(value / 1.7, -1, 1)))
    observation = np.asarray(values, dtype=np.float32)
    if observation.shape != (22,):
        raise ValueError(f"Deployment proprioception contract requires 22 values, got {observation.shape}.")
    return observation


def verified_pinch(state):
    """Require contact at both independently monitored gripper fingers."""
    contacts = state.get("finger_contacts", {}).get("lower", [])
    return len(contacts) >= 2 and all("RedBlock" in finger for finger in contacts[:2])


def run_policy(coordinator, checkpoint, task, max_steps=150):
    from stable_baselines3 import PPO

    model = PPO.load(checkpoint, device="cpu")
    config_path = Path(checkpoint).parent / "run_config.json"
    if not config_path.is_file():
        raise ValueError("Policy deployment requires run_config.json to verify its training contract.")
    config = json.loads(config_path.read_text(encoding="utf-8"))
    if config.get("task") != task:
        raise ValueError("Checkpoint task does not match the requested policy task.")
    if bool(config.get("focused", False)):
        raise ValueError("Task-masked diagnostic checkpoints cannot be deployed as general ROX policies.")

    limits = joint_limits()
    try:
        for _ in range(max_steps):
            state = coordinator.client.request("state")
            tip_local = np.asarray(state["effectors"]["lower"], dtype=np.float64)
            obs = {"obs": build_policy_observation(state),
                   **coordinator.vision.policy_observation()}
            expected = model.observation_space.spaces
            for key, value in obs.items():
                if key not in expected or expected[key].shape != value.shape:
                    raise ValueError(
                        f"Checkpoint camera/proprioception contract mismatch for {key}: "
                        f"received {value.shape}, expected "
                        f"{expected[key].shape if key in expected else 'missing'}."
                    )
            if set(expected) != set(obs):
                raise ValueError("Checkpoint observation keys do not match the live camera sensors.")
            action, _ = model.predict(obs, deterministic=True)
            action = np.clip(np.asarray(action).reshape(-1), -1, 1)
            if action.size != 20:
                raise ValueError("Checkpoint has an incompatible action space.")

            targets = state.get("targets")
            if not isinstance(targets, dict):
                raise ValueError("Live simulator state is missing commanded joint targets; policy action parity cannot be verified.")
            joints = {}
            for index, key in enumerate(ACTION_JOINT_ORDER):
                if key not in targets or key not in limits:
                    raise ValueError(f"Live simulator is missing target or safety limit for {key}.")
                step = 0.025 if "_grip" in key else 0.035
                joints[key] = incremental_target(targets[key], action[index], limits[key], step)

            coordinator.send(
                joints=joints,
                base={
                    "forward": float(action[18] * 0.25),
                    "yaw": float(action[19] * 0.25),
                },
            )

            # Verify outcomes from a fresh post-command simulator state, never
            # from the observation that was used to choose the action.
            verified_state = coordinator.client.request("state")
            if task == "reach":
                fresh_detection = coordinator.detect()
                if fresh_detection is not None:
                    fresh_target = chassis_local_target(
                        fresh_detection.position, verified_state["position"], verified_state["basis"]
                    )
                    fresh_tip = np.asarray(verified_state["effectors"]["lower"], dtype=np.float64)
                    if np.linalg.norm(fresh_target - fresh_tip) < 0.12:
                        return {"success": True, "reason": "Visual reaching tolerance verified after action."}
            if task == "navigate":
                fresh_detection = coordinator.detect()
                if fresh_detection is not None:
                    fresh_target = chassis_local_target(
                        fresh_detection.position, verified_state["position"], verified_state["basis"]
                    )
                    if np.linalg.norm(fresh_target[[0, 2]]) < 0.8:
                        return {"success": True, "reason": "Visual navigation tolerance verified after action."}
            if task == "grasp" and verified_pinch(verified_state):
                fresh_detection = coordinator.detect()
                if fresh_detection is not None:
                    fresh_target = chassis_local_target(
                        fresh_detection.position, verified_state["position"], verified_state["basis"]
                    )
                    fresh_tip = np.asarray(verified_state["effectors"]["lower"], dtype=np.float64)
                    if np.linalg.norm(fresh_target - fresh_tip) < 0.18:
                        return {"success": True, "reason": "Both fingers verify block contact after action."}
            if task in ("lift", "mobile") and "RedBlock" in verified_state["contacts"]["lower"]:
                if coordinator.client.request("verify_lift")["lifted"] and coordinator.vision.visible():
                    return {"success": True, "reason": "Lift verified after action."}

        return {"success": False, "reason": "Policy step limit reached."}
    finally:
        coordinator.controller.stop()

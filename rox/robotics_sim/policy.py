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
    f"{arm}_{joint}"
    for arm in ("right", "left", "lower")
    for joint in ("yaw", "shoulder", "elbow", "wrist", "grip1", "grip2")
]


def build_policy_observation(target_local, state):
    """Build the 25-value camera-grounded deployment vector used by non-place PPO tasks."""
    target = np.asarray(target_local, dtype=np.float64)
    tip = np.asarray(state["effectors"]["lower"], dtype=np.float64)
    if target.shape != (3,) or tip.shape != (3,):
        raise ValueError("Target and lower-effector positions must be 3D vectors.")
    if not np.all(np.isfinite(target)) or not np.all(np.isfinite(tip)):
        raise ValueError("Policy position observations must be finite.")
    values = [*np.clip(target / [5, 3, 5], -1, 1),
              *np.clip(tip / [2, 3, 2], -1, 1)]
    for key in OBSERVATION_JOINT_ORDER:
        value = float(state["joints"][key])
        if not np.isfinite(value):
            raise ValueError(f"Joint observation {key} is non-finite.")
        values.append(float(np.clip(value / 1.7, -1, 1)))
    observation = np.asarray(values, dtype=np.float32)
    if observation.shape != (25,):
        raise ValueError(f"Deployment observation contract requires 25 values, got {observation.shape}.")
    return observation


def verified_pinch(state):
    """Require contact at both independently monitored gripper fingers."""
    contacts = state.get("finger_contacts", {}).get("lower", [])
    return len(contacts) >= 2 and all("RedBlock" in finger for finger in contacts[:2])


def run_policy(coordinator, checkpoint, task, max_steps=150):
    from stable_baselines3 import PPO

    model = PPO.load(checkpoint, device="cpu")
    config_path = Path(checkpoint).parent / "run_config.json"
    focused = False
    if config_path.exists():
        config = json.loads(config_path.read_text(encoding="utf-8"))
        if config["task"] != task:
            raise ValueError("Checkpoint task does not match the requested policy task.")
        focused = bool(config["focused"])

    limits = joint_limits()
    try:
        for _ in range(max_steps):
            detection = coordinator.detect()
            if detection is None:
                return {"success": False, "reason": "Policy stopped after losing the target."}

            state = coordinator.client.request("state")
            target_local = chassis_local_target(
                detection.position, state["position"], state["basis"]
            )
            tip_local = np.asarray(state["effectors"]["lower"], dtype=np.float64)
            obs = build_policy_observation(target_local, state)
            expected_shape = model.observation_space["obs"].shape
            if expected_shape != obs.shape:
                raise ValueError(
                    f"Checkpoint expects observation shape {expected_shape}, got {obs.shape}. "
                    "Place checkpoints use a different 29-value contract and are not supported "
                    "by this camera-grounded runtime."
                )
            action, _ = model.predict({"obs": obs}, deterministic=True)
            action = np.clip(np.asarray(action).reshape(-1), -1, 1)
            if action.size != 20:
                raise ValueError("Checkpoint has an incompatible action space.")

            joints = {}
            i = 0
            for arm in ("left", "right", "lower"):
                for name in ("yaw", "shoulder", "elbow", "wrist", "grip1", "grip2"):
                    key = f"{arm}_{name}"
                    active = not focused or (
                        arm == "lower"
                        and task in ("reach", "grasp", "lift", "mobile")
                        and (task != "reach" or not name.startswith("grip"))
                    )
                    if active:
                        joints[key] = bounded_target(limits[key], action[i])
                    i += 1

            base_active = not focused or task in ("navigate", "mobile")
            coordinator.send(
                joints=joints,
                base={
                    "forward": float(action[18] * 0.25) if base_active else 0.0,
                    "yaw": float(action[19] * 0.25) if base_active else 0.0,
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

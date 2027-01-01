"""Run a Godot RL Agents PPO checkpoint through the same motion gate."""
from __future__ import annotations

import time
import json
from pathlib import Path
import numpy as np

from .control import joint_limits

POLICY_JOINT_ORDER = (
    "torso",
    "right_yaw", "right_shoulder", "right_elbow", "right_wrist", "right_grip1", "right_grip2",
    "left_yaw", "left_shoulder", "left_elbow", "left_wrist", "left_grip1", "left_grip2",
    "lower_yaw", "lower_shoulder", "lower_elbow", "lower_wrist", "lower_grip1", "lower_grip2",
)


def build_observation(target_position, effector_position, joints):
    """Build the exact 25-value observation used by agent.gd during PPO training."""
    target = np.asarray(target_position, dtype=np.float32)
    tip = np.asarray(effector_position, dtype=np.float32)
    if target.shape != (3,) or tip.shape != (3,):
        raise ValueError("Policy target and effector positions must be 3D vectors.")
    values = np.asarray([joints[key] for key in POLICY_JOINT_ORDER], dtype=np.float32)
    if values.shape != (len(POLICY_JOINT_ORDER),):
        raise ValueError("Policy joint state has an incompatible shape.")
    obs = np.concatenate((np.clip(target / [5, 3, 5], -1, 1),
                          np.clip(tip / [2, 3, 2], -1, 1),
                          np.clip(values / 1.7, -1, 1))).astype(np.float32)
    if obs.shape != (25,) or not np.isfinite(obs).all():
        raise ValueError("Policy observation is invalid or non-finite.")
    return obs


def target_in_chassis_frame(client, target_world_position):
    """Convert a camera-derived world point into the chassis frame used by PPO."""
    world = np.asarray(target_world_position, dtype=np.float32)
    if world.shape != (3,) or not np.isfinite(world).all():
        raise ValueError("Policy target position must be a finite 3D world-space vector.")
    response = client.request("world_to_chassis", position=world.tolist())
    local = np.asarray(response.get("position"), dtype=np.float32)
    if local.shape != (3,) or not np.isfinite(local).all():
        raise ValueError("Simulator returned an invalid chassis-frame target position.")
    return local


def bounded_target(limit, action):
    value = limit.minimum + (float(action)+1.0)*0.5*(limit.maximum-limit.minimum)
    return max(limit.minimum, min(limit.maximum, value))


def validate_policy_contract(task, observation_shape, action_shape):
    """Reject checkpoints whose observation/action contract is not implemented."""
    if task == "place":
        raise ValueError("Place policies need the 29-value goal-aware observation; deployment currently supports only the 25-value contract.")
    if tuple(observation_shape) != (25,):
        raise ValueError(f"Checkpoint observation shape {observation_shape} does not match the 25-value deployment contract.")
    if tuple(action_shape) != (20,):
        raise ValueError(f"Checkpoint action shape {action_shape} does not match the 20-value deployment contract.")


def run_policy(coordinator, checkpoint, task, max_steps=150):
    from stable_baselines3 import PPO
    checkpoint = Path(checkpoint)
    config_path = checkpoint.parent / "run_config.json"
    if not checkpoint.is_file():
        raise FileNotFoundError(f"Learned policy checkpoint does not exist: {checkpoint}")
    if not config_path.is_file():
        raise ValueError("Checkpoint is missing run_config.json; refusing deployment without training metadata.")
    config = json.loads(config_path.read_text(encoding="utf-8"))
    if not isinstance(config, dict) or config.get("task") != task:
        raise ValueError("Checkpoint task metadata does not match the requested policy task.")
    if not isinstance(config.get("focused"), bool):
        raise ValueError("Checkpoint metadata must declare its focused control mode.")
    focused = config["focused"]
    model = PPO.load(str(checkpoint), device="cpu")
    observation_space = model.observation_space
    if hasattr(observation_space, "spaces"):
        observation_space = observation_space.spaces["obs"]
    validate_policy_contract(task, observation_space.shape, model.action_space.shape)
    limits = joint_limits()
    try:
        for _ in range(max_steps):
            detection = coordinator.detect()
            if detection is None:
                return {"success": False, "reason": "Policy stopped after losing the target."}
            p = target_in_chassis_frame(coordinator.client, detection.position)
            if focused and task in ("reach", "grasp", "lift"):
                # Focused policies were trained only in this target region. Refuse
                # out-of-distribution starts instead of moving with a hand-coded
                # staging trajectory before pretending the policy is autonomous.
                if not (-1.18 <= p[0] <= -.92 and -.5 <= p[2] <= -.1):
                    return {"success": False,
                            "reason": "Target is outside this focused checkpoint's training region; no scripted repositioning was attempted."}
            state = coordinator.client.request("state")
            tip = state["effectors"]["lower"]
            obs = build_observation(p, tip, state["joints"])
            action, _ = model.predict({"obs": obs}, deterministic=True)
            action = np.clip(action.reshape(-1), -1, 1)
            if action.size != 20:
                raise ValueError("Checkpoint has an incompatible action space.")
            joints = {}
            i = 0
            for arm in ("left", "right", "lower"):
                for name in ("yaw", "shoulder", "elbow", "wrist", "grip1", "grip2"):
                    key = f"{arm}_{name}"
                    limit = limits[key]
                    if not focused or (arm == "lower" and task in ("reach", "grasp", "lift", "mobile")
                                       and (task != "reach" or not name.startswith("grip"))):
                        joints[key] = bounded_target(limit, action[i])
                    i += 1
            base_active = not focused or task in ("navigate", "mobile")
            coordinator.send(joints=joints, base={"forward":float(action[18]*.25) if base_active else 0.,
                                                  "yaw":float(action[19]*.25) if base_active else 0.})
            if task == "reach" and np.linalg.norm(p-tip) < .12:
                return {"success": True, "reason": "Visual reaching tolerance verified."}
            if task == "navigate" and np.linalg.norm(p[[0,2]]) < .8:
                return {"success": True, "reason": "Visual navigation tolerance verified."}
            if task == "grasp" and "RedBlock" in state["contacts"]["lower"]:
                return {"success": True, "reason": "Gripper contact and visual presence verified."}
            if task in ("lift", "mobile") and "RedBlock" in state["contacts"]["lower"]:
                if coordinator.client.request("verify_lift")["lifted"] and coordinator.vision.visible():
                    return {"success": True, "reason": "Lift verified."}
            time.sleep(.07)
        return {"success": False, "reason": "Policy step limit reached."}
    finally:
        coordinator.controller.stop()

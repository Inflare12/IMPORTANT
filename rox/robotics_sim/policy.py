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
    """Build the exact 24-value observation used by agent.gd during PPO training."""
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
    if obs.shape != (24,) or not np.isfinite(obs).all():
        raise ValueError("Policy observation is invalid or non-finite.")
    return obs


def bounded_target(limit, action):
    value = limit.minimum + (float(action)+1.0)*0.5*(limit.maximum-limit.minimum)
    return max(limit.minimum, min(limit.maximum, value))


def run_policy(coordinator, checkpoint, task, max_steps=150):
    from stable_baselines3 import PPO
    model = PPO.load(checkpoint, device="cpu")
    config_path = Path(checkpoint).parent / "run_config.json"
    focused = False
    if config_path.exists():
        config = json.loads(config_path.read_text(encoding="utf-8"))
        if config["task"] != task:
            raise ValueError("Checkpoint task does not match the requested policy task.")
        focused = config["focused"]
    limits = joint_limits()
    try:
        if focused and task in ("reach", "grasp", "lift"):
            # Match the visual target range used by the training episodes.
            for _ in range(60):
                detection = coordinator.detect()
                if detection is None:
                    return {"success": False, "reason": "Target lost while staging the policy."}
                p = detection.position
                if -1.18 <= p[0] <= -.92 and -.5 <= p[2] <= -.1:
                    coordinator.send(base={"forward": 0., "yaw": 0.})
                    time.sleep(.5)
                    break
                bearing = float(np.arctan2(p[2]+.292, max(.3, -p[0])))
                reply = coordinator.send(base={"forward": .12 if abs(bearing) < .18 else 0.,
                                                "yaw": float(np.clip(.8*bearing, -.2, .2))})
                if reply.get("base_blocked"):
                    return {"success": False, "reason": "Policy staging path blocked."}
                time.sleep(.12)
            else:
                return {"success": False, "reason": "Policy staging timed out."}
        for _ in range(max_steps):
            detection = coordinator.detect()
            if detection is None:
                return {"success": False, "reason": "Policy stopped after losing the target."}
            state = coordinator.client.request("state")
            p = detection.position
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

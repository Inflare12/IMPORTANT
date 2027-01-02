"""Validated task execution shared by text and voice entry points."""
from __future__ import annotations

import numpy as np

from rox.robotics.contracts import JointLimit, RobotCommand, CommandSink
from rox.robotics.controller import RobotController
from rox.robotics.safety import SafetySupervisor
from .perception import Perception


def joint_limits():
    limits = {"torso": JointLimit(-1.2, 1.2)}
    for arm in ("left", "right", "lower"):
        for name, bound in (("yaw", .7), ("shoulder", 1.35), ("elbow", 1.7), ("wrist", 1.7)):
            if arm == "lower" and name == "elbow":
                bound = 2.2
            limits[f"{arm}_{name}"] = JointLimit(-bound, bound)
        # robot.gd exposes both finger sliders in the same logical close/open
        # coordinate frame, with identical [-0.85, 0.65] limits on every arm.
        for finger in (1, 2):
            limits[f"{arm}_grip{finger}"] = JointLimit(-0.85, 0.65)
    return limits


class SimSink(CommandSink):
    def __init__(self, client):
        self.client = client

    def send(self, command):
        result = self.client.request("command", joints=command.joints, base=command.base)
        if not result.get("accepted"):
            raise RuntimeError("Simulator rejected the command.")
        return result

    def stop(self):
        self.client.request("stop")


class Coordinator:
    def __init__(self, client, *, execute: bool = False):
        self.client = client
        self.vision = Perception(client)
        self.controller = RobotController(SimSink(client), SafetySupervisor(joint_limits()))
        if execute:
            self.controller.safety.arm(operator_confirmed=True)

    def send(self, joints=None, base=None):
        return self.controller.send(RobotCommand(joints=joints or {}, base=base or {},
                                                 deadman=True, source="task_coordinator"))

    def detect(self):
        detections = self.vision.observe_all()
        self.depth_estimate = self.vision.estimate_depth(detections)
        if not detections:
            return None
        return min(detections, key=lambda d: (d.camera != "middle", d.uncertainty_m))

    def run(self, task: str, timeout: float = 25) -> dict:
        """Only run non-actuating perception tasks; all movement requires a learned policy."""
        if task in ("navigate", "pick", "place"):
            return {
                "success": False,
                "reason": (
                    f"{task} is disabled in the assistant executor: it is scripted, not learned. "
                    "Movement must be performed by an explicitly loaded, evaluated PPO policy; "
                    "no scripted or heuristic movement fallback is available."
                ),
            }
        if task == "scene":
            objects = self.vision.semantic_scene()
            return {
                "success": True,
                "objects": objects,
                "reason": f"Semantic detection completed with {len(objects)} observations.",
            }
        if task == "inspect":
            detection = self.detect()
            if detection is None:
                return {"success": False, "reason": "No red block detected."}
            result = {
                "success": True,
                "camera": detection.camera,
                "position": detection.position.tolist(),
                "uncertainty_m": detection.uncertainty_m,
            }
            if self.depth_estimate is not None:
                point, residual = self.depth_estimate
                if np.linalg.norm(point - detection.position) < 0.15:
                    result["multi_view_position"] = point.tolist()
                    result["ray_residual_m"] = residual
            return result
        raise ValueError("Unsupported task.")

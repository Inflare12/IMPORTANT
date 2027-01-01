"""Validated task execution shared by text and voice entry points."""
from __future__ import annotations

import time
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
        sign = -1 if arm == "right" else 1
        for finger, s in ((1, sign), (2, -sign)):
            limits[f"{arm}_grip{finger}"] = JointLimit(min(-s*.85, s*.65), max(-s*.85, s*.65))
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
        self.last_grasp_position = None
        self.object_held = False
        self.avoidance_attempts = 0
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
        # Prefer the lowest calibrated position uncertainty; use the middle camera only to break ties.
        return min(detections, key=lambda d: (d.uncertainty_m, d.camera != "middle"))

    def run(self, task: str, timeout: float = 25) -> dict:
        if task not in ("cameras", "inspect", "scene", "navigate", "pick", "place"):
            raise ValueError("Unsupported task.")
        deadline = time.monotonic() + timeout
        self.avoidance_attempts = 0
        try:
            if task == "cameras":
                cameras = []
                for camera in ("top", "middle", "lower"):
                    frame = self.client.request("frame", camera=camera)
                    detections = self.vision.observe(camera)
                    cameras.append({"name": camera, "connected": frame.get("camera") == camera,
                                    "frame_received": bool(frame.get("png")),
                                    "resolution": [frame.get("width"), frame.get("height")],
                                    "red_block_detections": len(detections),
                                    "boxes": [list(d.bbox) for d in detections]})
                return {"success": all(item["connected"] and item["frame_received"] for item in cameras),
                        "cameras": cameras,
                        "reason": "Camera feeds queried directly from the simulator."}
            if task == "scene":
                objects = self.vision.semantic_scene()
                return {"success": True, "objects": objects,
                        "reason": f"Semantic detection completed with {len(objects)} observations."}
            if task == "place":
                if not self.object_held or self.last_grasp_position is None:
                    return {"success": False,
                            "reason": "No verified held block in this session. Pick up the block first."}
                return self._place(deadline)
            if task == "navigate" and self.object_held:
                return {"success": False,
                        "reason": "Navigation while holding a block is disabled because placement coordinates are chassis-relative. Place the block before moving the chassis."}
            if task == "pick" and self.object_held:
                return {"success": False, "reason": "ROX is already holding the verified block."}
            if task == "pick":
                parked = {"lower_yaw": -.65, "lower_shoulder": -.65,
                          "lower_elbow": 1.2, "lower_wrist": -.55,
                          "lower_grip1": -.8, "lower_grip2": .8}
                if not self._hold(parked, min(deadline, time.monotonic()+5)):
                    return {"success": False, "reason": "Could not park the lower arm."}
            detection = self.detect()
            if not detection:
                return {"success": False, "reason": "No red block detected."}
            if task == "inspect":
                result = {"success": True, "camera": detection.camera,
                        "position": detection.position.tolist(), "uncertainty_m": detection.uncertainty_m}
                if self.depth_estimate is not None:
                    point, residual = self.depth_estimate
                    if np.linalg.norm(point - detection.position) < .15:
                        result["multi_view_position"] = point.tolist()
                        result["ray_residual_m"] = residual
                return result
            while time.monotonic() < deadline:
                p = detection.position
                if task == "navigate":
                    if np.linalg.norm(p[[0, 2]]) < 0.85:
                        return {"success": True, "reason": "Visual target within 0.85 m."}
                else:
                    # Approach until the lower arm can reach a point above the block.
                    approach = p.copy()
                    approach[1] += 0.12
                    ik = self.client.request("ik", arm="lower", target=approach.tolist())["joints"]
                    grasp = self.client.request("ik", arm="lower", target=p.tolist())["joints"]
                    if ik and grasp and -1.08 < p[0] < -0.85 and abs(p[2]+0.292) < .12:
                        result = self._pick(p, ik, deadline)
                        return result
                bearing = float(np.arctan2(p[2] + (0.292 if task in ("pick", "place") else 0), max(0.3, -p[0])))
                yaw = float(np.clip(bearing * 0.8, -.2, .2))
                forward = 0.15 if abs(bearing) < .18 else 0.0
                command = self.send(base={"forward": forward, "yaw": yaw})
                if command.get("base_blocked"):
                    self.send(base={"forward": 0, "yaw": 0})
                    self.avoidance_attempts += 1
                    if self.avoidance_attempts > 2 or time.monotonic()+1 > deadline:
                        return {"success": False, "reason": "Chassis path remains blocked."}
                    reverse = self.send(base={"forward": -.08, "yaw": 0})
                    if reverse.get("base_blocked"):
                        return {"success": False, "reason": "Chassis reverse path is blocked."}
                    time.sleep(.35)
                    self.send(base={"forward": 0, "yaw": .15 if self.avoidance_attempts % 2 else -.15})
                    time.sleep(.35)
                time.sleep(.12)
                detection = self.detect()
                if detection is None:
                    self.send(base={"forward": 0, "yaw": 0})
                    for _ in range(4):
                        time.sleep(.1)
                        detection = self.detect()
                        if detection is not None:
                            break
                    if detection is None:
                        return {"success": False, "reason": "Target lost during approach."}
            return {"success": False, "reason": "Approach timed out."}
        finally:
            if task not in ("inspect", "scene") and self.controller.safety.state.value == "armed":
                self.controller.stop()

    def _hold(self, joints, deadline, tolerance=.07):
        while time.monotonic() < deadline:
            self.send(joints=joints, base={"forward": 0, "yaw": 0})
            state = self.client.request("state")
            if all(abs(state["joints"][k]-v) < (tolerance if "grip" in k else .05)
                   for k, v in joints.items()):
                return True
            time.sleep(.08)
        return False

    def _pick(self, position, approach, deadline):
        # Never let a failed retry reuse a previous grasp's placement coordinates.
        self.object_held = False
        self.last_grasp_position = None
        self.send(base={"forward": 0, "yaw": 0})
        time.sleep(.6)
        settled = self.detect()
        if settled is None:
            return {"success": False, "reason": "Target lost while braking."}
        position = settled.position
        above = position.copy()
        direction = np.array([position[0]+.333, 0, position[2]+.292])
        direction /= max(1e-6, np.linalg.norm(direction))
        above -= direction * .14
        above[1] += .12
        approach = self.client.request("ik", arm="lower", target=above.tolist())["joints"]
        if not approach:
            return {"success": False, "reason": "Target moved outside the approach workspace."}
        observed_at = time.monotonic()
        if not self._hold(approach, min(deadline, time.monotonic()+5)):
            return {"success": False, "reason": "Pre-grasp motion blocked or timed out."}
        fresh = self.detect()
        if fresh is None and time.monotonic() - observed_at > 2:
            return {"success": False, "reason": "Target lost before grasp."}
        # A stationary block may briefly be occluded by the approaching gripper.
        location = position
        for retreat in (.14, .09, .045, 0):
            point = location - direction * retreat
            grasp = self.client.request("ik", arm="lower", target=point.tolist())["joints"]
            if not grasp:
                return {"success": False, "reason": "Grasp pose is outside the reachable workspace."}
            if not self._hold(grasp, min(deadline, time.monotonic()+3)):
                return {"success": False, "reason": "Grasp motion blocked or timed out."}
        closed = {**grasp, "lower_grip1": .55, "lower_grip2": -.55}
        if not self._hold(closed, min(deadline, time.monotonic()+3), tolerance=.25):
            # Contact can prevent the fingers reaching their requested angle.
            pass
        for _ in range(4):
            self.send(joints=closed, base={"forward": 0, "yaw": 0})
            time.sleep(.1)
        state = self.client.request("state")
        if "RedBlock" not in state["contacts"]["lower"]:
            return {"success": False, "reason": "Gripper contact was not detected."}
        for height in (.03, .06, .09, .12, .15):
            lift = location.copy()
            lift[1] += height
            lifted = self.client.request("ik", arm="lower", target=lift.tolist())["joints"]
            if not lifted or not self._hold({**lifted, "lower_grip1": .55, "lower_grip2": -.55},
                                            min(deadline, time.monotonic()+2), tolerance=1.6):
                return {"success": False, "reason": "Lift was blocked or timed out."}
        state = self.client.request("state")
        contact = "RedBlock" in state.get("contacts", {}).get("lower", [])
        lift_check = self.client.request("verify_lift")
        success = self._lift_is_verified(contact, lift_check)
        self.object_held = bool(success)
        self.last_grasp_position = position.copy() if success else None
        height = lift_check.get("height_m") if isinstance(lift_check, dict) else None
        return {"success": bool(success), "height_m": height,
                "reason": "Block lift and lower-gripper contact verified." if success
                else "Block lift or lower-gripper contact could not be verified."}

    @staticmethod
    def _lift_is_verified(contact, result):
        if not contact or not isinstance(result, dict):
            return False
        height = result.get("height_m")
        return (result.get("lifted") is True
                and result.get("gripper_contact") is True
                and isinstance(height, (int, float))
                and np.isfinite(height))

    def _place(self, deadline):
        """Move the held block to a nearby floor location and verify release."""
        if self.last_grasp_position is None:
            return {"success": False, "reason": "No verified grasp location."}
        goal = None
        for dz in (.20, -.20):
            candidate = self.last_grasp_position + np.array([0, 0, dz])
            points = [candidate + np.array([0, h, 0]) for h in (.18, .12, .06, .01)]
            poses = [self.client.request("ik", arm="lower", target=p.tolist())["joints"] for p in points]
            if all(poses):
                goal = candidate
                break
        if goal is None:
            return {"success": False, "reason": "Nearby placement locations are unreachable."}
        closed = {"lower_grip1": .55, "lower_grip2": -.55}
        for pose in poses:
            if not self._hold({**pose, **closed}, min(deadline, time.monotonic()+3), tolerance=1.6):
                return {"success": False, "reason": "Placement motion was blocked."}
        opened = {**poses[-1], "lower_grip1": -.8, "lower_grip2": .8}
        self._hold(opened, min(deadline, time.monotonic()+2), tolerance=.25)
        time.sleep(.7)
        state = self.client.request("state")
        placed = self.client.request("verify_place", target=goal.tolist())["placed"]
        success = placed and "RedBlock" not in state["contacts"]["lower"] and self.vision.visible()
        if success:
            self.object_held = False
            self.last_grasp_position = None
        return {"success": bool(success), "reason": "Placement and release verified." if success
                else "Placement or release could not be verified."}

"""Calibrated RGB detection for the simulation's red block."""
from __future__ import annotations

import base64
from dataclasses import dataclass
import contextlib
import importlib.util
import math
from pathlib import Path
import sys
import time

import cv2
import numpy as np


@dataclass
class Detection:
    camera: str
    label: str
    bbox: tuple[int, int, int, int]
    position: np.ndarray
    confidence: float
    timestamp: float
    uncertainty_m: float
    ray_origin: np.ndarray | None = None
    ray_direction: np.ndarray | None = None


def camera_ray(frame, u, v, width, height):
    focal = height / (2 * math.tan(math.radians(frame["fov"]) / 2))
    ray = np.asarray(frame["basis"], dtype=float).T @ np.array(
        [(u-width/2)/focal, -(v-height/2)/focal, -1.0])
    return np.asarray(frame["origin"], dtype=float), ray / np.linalg.norm(ray)


def triangulate(detections):
    """Estimate a shared point from independent camera rays and return residual."""
    best = {}
    for d in detections:
        if d.ray_origin is not None and d.ray_direction is not None:
            if d.camera not in best or d.bbox[2]*d.bbox[3] > best[d.camera].bbox[2]*best[d.camera].bbox[3]:
                best[d.camera] = d
    rays = [(d.ray_origin, d.ray_direction) for d in best.values()]
    if len(rays) < 2:
        return None
    matrices = [np.eye(3)-np.outer(r, r) for _, r in rays]
    a = sum(matrices)
    if np.linalg.cond(a) > 1000:
        return None
    p = np.linalg.solve(a, sum(m @ o for m, (o, _) in zip(matrices, rays)))
    if any(np.dot(p-o, r) <= 0 for o, r in rays):
        return None
    error = max(float(np.linalg.norm(m @ (p-o))) for m, (o, _) in zip(matrices, rays))
    return p, error


def project_to_plane(frame: dict, u: float, v: float, width: int, height: int) -> np.ndarray | None:
    """Intersect a calibrated camera ray with the block-center resting plane."""
    focal = height / (2 * math.tan(math.radians(frame["fov"]) / 2))
    basis = np.asarray(frame["basis"], dtype=float).T  # Godot basis columns
    ray = basis @ np.array([(u-width/2)/focal, -(v-height/2)/focal, -1.0])
    origin = np.asarray(frame["origin"], dtype=float)
    normal = np.asarray(frame["plane_normal"], dtype=float)
    point = np.asarray(frame["plane_point"], dtype=float)
    denominator = float(normal @ ray)
    if abs(denominator) < 0.08:
        return None
    distance = float(normal @ (point-origin)) / denominator
    if not 0 < distance < 12:
        return None
    return origin + distance * ray


def fit_block(frame, bbox, width, height):
    """Fit the known 16 cm cube's projected bounds to the observed RGB bounds."""
    x, y, w, h = bbox
    initial = project_to_plane(frame, x+w/2, y+h/2, width, height)
    if initial is None:
        return None
    if x <= 1 or y <= 1 or x+w >= width-1 or y+h >= height-1:
        return initial
    normal = np.asarray(frame["plane_normal"])
    ex, ez = np.asarray(frame["plane_x"]), np.asarray(frame["plane_z"])
    basis = np.asarray(frame["basis"]).T
    origin = np.asarray(frame["origin"])
    corners = np.array([a*ex+b*normal+c*ez for a in (-.08,.08)
                        for b in (-.08,.08) for c in (-.08,.08)])
    focal = height / (2*math.tan(math.radians(frame["fov"])/2))
    def bounds(center):
        points = (basis.T @ (center + corners - origin).T).T
        if np.any(points[:, 2] >= -.02):
            return None
        uv = np.column_stack((width/2 + focal*points[:,0]/-points[:,2],
                              height/2 - focal*points[:,1]/-points[:,2]))
        return np.array([*uv.min(axis=0), *uv.max(axis=0)])
    goal = np.array([x,y,x+w,y+h])
    p = initial.copy()
    for _ in range(8):
        b = bounds(p)
        bx, bz = bounds(p+ex*.001), bounds(p+ez*.001)
        if b is None or bx is None or bz is None:
            break
        jac = np.column_stack(((bx-b)/.001, (bz-b)/.001))
        delta = np.linalg.lstsq(jac, goal-b, rcond=None)[0]
        p += ex*float(np.clip(delta[0],-.1,.1)) + ez*float(np.clip(delta[1],-.1,.1))
    return p


class Perception:
    def __init__(self, client):
        self.client = client
        self.tracks: dict[str, Detection] = {}
        self.semantic_detector = None

    def policy_observation(self) -> dict[str, np.ndarray]:
        """Return the three raw RGB camera tensors used by the learned PPO policy."""
        observations = {}
        for camera in ("top", "middle", "lower"):
            frame = self.client.request("frame", camera=camera)
            if frame.get("camera") != camera:
                raise ValueError(f"Camera identity mismatch for {camera}.")
            encoded = base64.b64decode(frame["png"], validate=True)
            image = cv2.imdecode(np.frombuffer(encoded, np.uint8), cv2.IMREAD_COLOR)
            if image is None or image.shape[:2] != (480, 640):
                raise ValueError(f"Invalid {camera} policy camera frame.")
            rgb = cv2.cvtColor(cv2.resize(image, (64, 64), interpolation=cv2.INTER_LANCZOS4),
                               cv2.COLOR_BGR2RGB)
            observations[f"{camera}_vision2d"] = np.ascontiguousarray(rgb, dtype=np.uint8)
        return observations

    def semantic_scene(self, model_path=None):
        """Run the existing ROX YOLO detector on each rendered camera feed."""
        root = Path(__file__).resolve().parents[2]
        model = Path(model_path) if model_path else Path(__file__).parent / "models/yolov8n.pt"
        if not model.is_file():
            raise FileNotFoundError(f"Install the YOLO weights at {model}.")
        if self.semantic_detector is None:
            source = root / "Other data/Roux/AI/object_detector.py"
            spec = importlib.util.spec_from_file_location("rox_existing_detector", source)
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
            with contextlib.redirect_stdout(sys.stderr):
                self.semantic_detector = module.ObjectDetector(model)
        observations = []
        for camera in ("top", "middle", "lower"):
            frame = self.client.request("frame", camera=camera)
            if frame["camera"] != camera:
                raise ValueError("Camera identity mismatch.")
            image = cv2.imdecode(np.frombuffer(base64.b64decode(frame["png"]), np.uint8), cv2.IMREAD_COLOR)
            if image is None:
                raise ValueError("Invalid camera image.")
            result = self.semantic_detector.detect(image)
            height, width = image.shape[:2]
            floor_frame = dict(frame)
            floor_frame["plane_point"] = (np.asarray(frame["plane_point"]) -
                                          .08*np.asarray(frame["plane_normal"])).tolist()
            for box in result.boxes:
                x1, y1, x2, y2 = map(float, box.xyxy[0])
                label = result.names[int(box.cls[0])]
                position = project_to_plane(floor_frame, (x1+x2)/2, y2, width, height)
                observations.append({"camera": camera, "label": label,
                    "confidence": float(box.conf[0]), "bbox": [x1,y1,x2,y2],
                    "floor_contact_estimate": position.tolist() if position is not None else None})
        return observations

    def observe(self, camera: str) -> list[Detection]:
        frame = self.client.request("frame", camera=camera)
        if frame["camera"] != camera:
            raise ValueError("Camera identity mismatch.")
        image = cv2.imdecode(np.frombuffer(base64.b64decode(frame["png"]), np.uint8), cv2.IMREAD_COLOR)
        if image is None:
            raise ValueError("Invalid camera image.")
        # Red chroma segmentation followed by connected component classification.
        hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
        mask = cv2.bitwise_or(cv2.inRange(hsv, (0, 100, 65), (12, 255, 255)),
                              cv2.inRange(hsv, (168, 100, 65), (179, 255, 255)))
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
        count, _, stats, _ = cv2.connectedComponentsWithStats(mask)
        found = []
        height, width = image.shape[:2]
        for x, y, w, h, area in stats[1:count]:
            if area < 20 or w < 4 or h < 4:
                continue
            position = fit_block(frame, (x,y,w,h), width, height)
            if position is None:
                continue
            detection = Detection(camera, "red_block", (int(x), int(y), int(w), int(h)),
                                  position, min(1.0, float(area)/(w*h)), time.monotonic(),
                                  max(0.04, 0.12 * float(np.linalg.norm(position))))
            detection.ray_origin, detection.ray_direction = camera_ray(frame, x+w/2, y+h/2, width, height)
            found.append(detection)
        if found:
            best = max(found, key=lambda d: d.bbox[2]*d.bbox[3])
            old = self.tracks.get(camera)
            if old and time.monotonic()-old.timestamp < 0.5:
                # Filter in the current chassis frame only when the camera is stationary.
                if np.linalg.norm(best.position-old.position) < 0.05:
                    best.position = 0.7*best.position + 0.3*old.position
            self.tracks[camera] = best
        else:
            self.tracks.pop(camera, None)
        return found

    def observe_all(self) -> list[Detection]:
        return [d for camera in ("top", "middle", "lower") for d in self.observe(camera)]

    def estimate_depth(self, detections):
        """Return a multi-view estimate only when independent rays agree."""
        result = triangulate(detections)
        if result is None or result[1] > .06:
            return None
        return result

    def visible(self) -> bool:
        """Check image presence without projecting a lifted object onto the floor."""
        for camera in ("middle", "top", "lower"):
            frame = self.client.request("frame", camera=camera)
            image = cv2.imdecode(np.frombuffer(base64.b64decode(frame["png"]), np.uint8), cv2.IMREAD_COLOR)
            if image is None:
                continue
            b, g, r = cv2.split(image.astype(np.int16))
            if np.count_nonzero((r > 100) & (r > 1.6*g+30) & (r > 1.6*b+30)) > 25:
                return True
        return False

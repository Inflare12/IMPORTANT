from __future__ import annotations

"""Camera-only observation wrapper for the ROX simulated reach task."""
import io
from typing import Any

import numpy as np
from gymnasium import Env, spaces
from PIL import Image

from rox.robotics.godot_env import GodotReachEnv


class VisionReachEnv(Env):
    """Expose only YOLO detections to the policy; retain simulator reward for training.

    The policy observation never includes target world position, joint state, or
    simulator target coordinates. Godot's privileged reach reward is used only
    as the training signal, not as an input feature.
    """
    metadata = {"render_modes": ["human"]}

    def __init__(self, env: GodotReachEnv, detector: Any, *, target_label: str = "training_target"):
        super().__init__()
        if not isinstance(env, GodotReachEnv):
            raise TypeError("env must be a GodotReachEnv.")
        if not callable(getattr(detector, "detect", None)):
            raise TypeError("detector must provide detect(image).")
        if not isinstance(target_label, str) or not target_label.strip():
            raise ValueError("target_label cannot be empty.")
        self.env = env
        self.detector = detector
        self.target_label = target_label.casefold()
        self.action_space = env.action_space
        self.observation_space = spaces.Box(
            low=np.array([-1, -1, 0, 0, 0, 0], dtype=np.float32),
            high=np.ones(6, dtype=np.float32),
            dtype=np.float32,
        )

    def _camera_observation(self) -> np.ndarray:
        frame_bytes = self.env.capture_frame()
        image = np.asarray(Image.open(io.BytesIO(frame_bytes)).convert("RGB"))
        result = self.detector.detect(image)
        matches = [
            item for item in result.objects
            if item.label.casefold() == self.target_label
            and item.bbox_xyxy is not None
        ]
        if not matches:
            return np.zeros(6, dtype=np.float32)
        item = max(matches, key=lambda detection: detection.confidence)
        width, height = result.image_size or (image.shape[1], image.shape[0])
        x1, y1, x2, y2 = item.bbox_xyxy
        center_x = ((x1 + x2) * 0.5 / width) * 2.0 - 1.0
        center_y = ((y1 + y2) * 0.5 / height) * 2.0 - 1.0
        box_width = max(0.0, min(1.0, (x2 - x1) / width))
        box_height = max(0.0, min(1.0, (y2 - y1) / height))
        return np.array([
            np.clip(center_x, -1.0, 1.0),
            np.clip(center_y, -1.0, 1.0),
            box_width,
            box_height,
            np.clip(item.confidence, 0.0, 1.0),
            1.0,
        ], dtype=np.float32)

    def reset(self, *, seed: int | None = None, options: dict | None = None):
        super().reset(seed=seed)
        self.env.reset(seed=seed, options=options)
        return self._camera_observation(), {}

    def step(self, action):
        _, reward, terminated, truncated, info = self.env.step(action)
        observation = self._camera_observation()
        # Explicitly identify the privileged reward / visual observation split.
        info = dict(info)
        info["policy_observation_source"] = "yolo_camera_detection"
        info["training_reward_source"] = "godot_simulator_privileged_reward"
        return observation, reward, terminated, truncated, info

    def close(self):
        self.env.close()

from __future__ import annotations

import io

import numpy as np
import pytest

pytest.importorskip("PIL")
from PIL import Image

from rox.robotics.godot_env import GodotReachEnv
from rox.robotics.multimodal import DetectedObject, PerceptionFrame
from rox.robotics.vision_policy import VisionReachEnv


class FakeDetector:
    def detect(self, image):
        height, width = image.shape[:2]
        return PerceptionFrame(
            timestamp=1.0,
            source="test-detector",
            objects=(DetectedObject(
                label="training_target",
                confidence=0.9,
                center_xy=(width / 2, height / 2),
                bbox_xyxy=(width / 4, height / 4, width * 3 / 4, height * 3 / 4),
            ),),
            image_size=(width, height),
        )


def fake_godot_env():
    env = object.__new__(GodotReachEnv)
    env.action_space = __import__("gymnasium").spaces.Box(-1.0, 1.0, shape=(18,), dtype=np.float32)
    env.capture_frame = lambda: make_png()
    env.reset = lambda seed=None, options=None: (np.full(30, 0.77, dtype=np.float32), {})
    env.step = lambda action: (np.full(30, 0.77, dtype=np.float32), 1.25, False, False, {})
    env.close = lambda: None
    return env


def make_png():
    stream = io.BytesIO()
    Image.new("RGB", (100, 80), "white").save(stream, format="PNG")
    return stream.getvalue()


def test_visual_policy_observation_comes_from_camera_detection_only():
    wrapped = VisionReachEnv(fake_godot_env(), FakeDetector())
    observation, _ = wrapped.reset(seed=1)
    assert observation.shape == (6,)
    assert observation.dtype == np.float32
    assert np.allclose(observation, [0, 0, 0.5, 0.5, 0.9, 1])
    assert not np.any(np.isclose(observation, 0.77))


def test_visual_policy_step_preserves_reward_but_never_returns_ground_truth_vector():
    wrapped = VisionReachEnv(fake_godot_env(), FakeDetector())
    observation, reward, terminated, truncated, info = wrapped.step(np.zeros(18, dtype=np.float32))
    assert observation.shape == (6,)
    assert reward == 1.25
    assert not terminated and not truncated
    assert info["policy_observation_source"] == "yolo_camera_detection"
    assert info["training_reward_source"] == "godot_simulator_privileged_reward"


def test_visual_policy_rejects_detector_without_detect_method():
    with pytest.raises(TypeError, match="detect"):
        VisionReachEnv(fake_godot_env(), object())

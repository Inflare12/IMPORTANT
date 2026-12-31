"""Modular speech, perception, and task-routing contracts for ROX.

Hardware and model backends are injected. This module deliberately does not claim
that a text command or detector is trained merely because an adapter is present.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import math
from time import time
from typing import Any, Callable, Protocol


@dataclass(frozen=True)
class DetectedObject:
    label: str
    confidence: float
    center_xy: tuple[float, float] | None = None
    distance_m: float | None = None
    bbox_xyxy: tuple[float, float, float, float] | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.label, str) or not self.label.strip():
            raise ValueError("Detected object label cannot be empty.")
        if isinstance(self.confidence, bool) or not isinstance(self.confidence, (int, float)) or not math.isfinite(self.confidence) or not 0.0 <= self.confidence <= 1.0:
            raise ValueError("Detection confidence must be finite and between 0 and 1.")
        if self.distance_m is not None and (
            isinstance(self.distance_m, bool) or not isinstance(self.distance_m, (int, float))
            or not math.isfinite(self.distance_m) or self.distance_m < 0
        ):
            raise ValueError("Object distance must be finite and non-negative.")
        if self.center_xy is not None and (
            len(self.center_xy) != 2 or not all(math.isfinite(value) for value in self.center_xy)
        ):
            raise ValueError("Detection center must contain two finite pixel coordinates.")
        if self.bbox_xyxy is not None:
            if len(self.bbox_xyxy) != 4 or not all(math.isfinite(v) for v in self.bbox_xyxy):
                raise ValueError("Bounding box must contain four finite coordinates.")
            x1, y1, x2, y2 = self.bbox_xyxy
            if x2 < x1 or y2 < y1:
                raise ValueError("Bounding box coordinates must be ordered.")


@dataclass(frozen=True)
class PerceptionFrame:
    timestamp: float
    source: str
    objects: tuple[DetectedObject, ...] = ()
    health: str = "ok"
    image_size: tuple[int, int] | None = None

    def __post_init__(self) -> None:
        if not math.isfinite(self.timestamp) or self.timestamp < 0:
            raise ValueError("Perception timestamp must be finite and non-negative.")
        if not isinstance(self.source, str) or not self.source.strip():
            raise ValueError("Perception source must be identified.")
        if not isinstance(self.health, str) or not self.health.strip():
            raise ValueError("Perception health status must be identified.")
        if self.image_size is not None and (
            len(self.image_size) != 2
            or any(isinstance(value, bool) or not isinstance(value, int) or value <= 0 for value in self.image_size)
        ):
            raise ValueError("Image size must contain positive integer width and height.")


@dataclass(frozen=True)
class SpeechResult:
    text: str
    confidence: float | None = None
    language: str = "en"

    def __post_init__(self) -> None:
        if not isinstance(self.text, str):
            raise ValueError("Speech text must be a string.")
        if self.confidence is not None and (
            isinstance(self.confidence, bool) or not isinstance(self.confidence, (int, float))
            or not math.isfinite(self.confidence) or not 0.0 <= self.confidence <= 1.0
        ):
            raise ValueError("Speech confidence must be finite and between 0 and 1.")
        if not isinstance(self.language, str) or not self.language.strip():
            raise ValueError("Speech language must be identified.")


@dataclass(frozen=True)
class TaskRequest:
    task: str
    target: str | None = None
    destination: str | None = None
    source: str = "text"
    confidence: float = 1.0
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not isinstance(self.task, str) or not self.task.strip():
            raise ValueError("Task name cannot be empty.")
        if not isinstance(self.source, str) or not self.source.strip():
            raise ValueError("Task source cannot be empty.")
        if isinstance(self.confidence, bool) or not isinstance(self.confidence, (int, float)) or not math.isfinite(self.confidence) or not 0.0 <= self.confidence <= 1.0:
            raise ValueError("Task confidence must be finite and between 0 and 1.")


class VisionBackend(Protocol):
    def detect(self, frame: Any) -> PerceptionFrame: ...


class SpeechRecognitionBackend(Protocol):
    def transcribe(self, audio: Any) -> SpeechResult: ...


class SpeechOutputBackend(Protocol):
    def speak(self, text: str) -> None: ...


class CommandRouter:
    """Small deterministic baseline; replace with a learned NLU model when evaluated."""

    _verbs = {
        "navigate": ("go to", "move to", "navigate to", "come to"),
        "find": ("find", "look for", "where is", "locate"),
        "pick": ("pick up", "take", "grab"),
        "deliver": ("deliver", "bring", "carry"),
        "inspect": ("inspect", "check", "look at"),
        "stop": ("stop", "halt", "freeze"),
    }

    def parse(self, text: str, *, source: str = "text") -> TaskRequest:
        normalized = " ".join(text.lower().strip().split())
        if not normalized:
            raise ValueError("Command text cannot be empty.")
        # Remove common polite/request prefixes before matching the task verb.
        for prefix in ("please ", "can you ", "could you ", "would you "):
            if normalized.startswith(prefix):
                normalized = normalized[len(prefix):].strip()
                break
        for task, phrases in self._verbs.items():
            for phrase in phrases:
                if normalized == phrase or normalized.startswith(phrase + " "):
                    target = normalized[len(phrase):].strip(" .,!?:")
                    return TaskRequest(task=task, target=target or None, source=source)
        return TaskRequest(task="clarify", target=normalized, source=source, confidence=0.0)


class TaskCoordinator:
    """Connects speech/perception outputs to a task router without owning robot motion."""

    def __init__(
        self,
        router: CommandRouter | None = None,
        *,
        minimum_detection_confidence: float = 0.55,
        minimum_speech_confidence: float = 0.55,
        max_perception_age_s: float = 0.5,
        clock: Callable[[], float] = time,
    ) -> None:
        for name, threshold in (
            ("detection", minimum_detection_confidence),
            ("speech", minimum_speech_confidence),
        ):
            if isinstance(threshold, bool) or not isinstance(threshold, (int, float)) or not math.isfinite(threshold) or not 0.0 <= threshold <= 1.0:
                raise ValueError(f"{name.title()} confidence threshold must be finite and in [0, 1].")
        if isinstance(max_perception_age_s, bool) or not isinstance(max_perception_age_s, (int, float)) or not math.isfinite(max_perception_age_s) or max_perception_age_s <= 0:
            raise ValueError("Maximum perception age must be finite and positive.")
        if not callable(clock):
            raise TypeError("Perception clock must be callable.")
        self.router = router or CommandRouter()
        self.minimum_detection_confidence = float(minimum_detection_confidence)
        self.minimum_speech_confidence = float(minimum_speech_confidence)
        self.max_perception_age_s = float(max_perception_age_s)
        self._clock = clock

    def from_speech(self, result: SpeechResult) -> TaskRequest:
        request = self.router.parse(result.text, source="speech")
        if result.confidence is not None:
            if result.confidence < self.minimum_speech_confidence or not result.text.strip():
                return TaskRequest(
                    task="clarify",
                    target=result.text.strip() or None,
                    source="speech",
                    confidence=float(result.confidence),
                )
            return TaskRequest(
                task=request.task,
                target=request.target,
                destination=request.destination,
                source="speech",
                confidence=float(result.confidence),
                metadata=request.metadata,
            )
        return request

    def grounded_objects(self, frame: PerceptionFrame) -> tuple[DetectedObject, ...]:
        if frame.health != "ok":
            return ()
        now = self._clock()
        if not math.isfinite(now) or now < frame.timestamp or now - frame.timestamp > self.max_perception_age_s:
            return ()
        return tuple(
            item for item in frame.objects
            if item.confidence >= self.minimum_detection_confidence
        )

    def resolve_target(
        self, request: TaskRequest, frame: PerceptionFrame
    ) -> DetectedObject | None:
        if not request.target:
            return None
        candidates = [
            item for item in self.grounded_objects(frame)
            if item.label.lower() == request.target.lower()
        ]
        return max(candidates, key=lambda item: item.confidence, default=None)

def _image_region(item: DetectedObject, image_size: tuple[int, int] | None) -> str | None:
    """Return a coarse image region, not a physical/world coordinate."""
    if item.center_xy is None or image_size is None:
        return None
    width, height = image_size
    if width <= 0 or height <= 0:
        return None
    x, y = item.center_xy
    horizontal = "left" if x < width / 3 else "right" if x >= 2 * width / 3 else "center"
    vertical = "top" if y < height / 3 else "bottom" if y >= 2 * height / 3 else "middle"
    if horizontal == "center" and vertical == "middle":
        return "center"
    return f"{vertical}-{horizontal}" if vertical != "middle" else horizontal


def describe_perception(
    frame: PerceptionFrame,
    *,
    target: str | None = None,
    minimum_confidence: float = 0.55,
) -> str:
    """Describe only detections present in one captured frame.

    This is an inventory/lookup response, not object localization for motion.
    """
    if not 0.0 <= minimum_confidence <= 1.0:
        raise ValueError("Detection confidence threshold must be in [0, 1].")
    if frame.health != "ok":
        return "Camera perception is unhealthy; I cannot confirm what is visible."
    objects = tuple(
        item for item in frame.objects
        if item.confidence >= minimum_confidence
    )
    if target:
        matches = [item for item in objects if item.label.casefold() == target.casefold()]
        if not matches:
            return f"I cannot detect a {target} in the current camera frame."
        best = max(matches, key=lambda item: item.confidence)
        position = _image_region(best, frame.image_size)
        suffix = f", in the {position} of the image" if position else ""
        return f"I detect a {best.label} with {best.confidence:.0%} confidence{suffix} in the current camera frame."
    if not objects:
        return "I detect no objects above the confidence threshold in the current camera frame."
    counts: dict[str, tuple[int, float]] = {}
    for item in objects:
        count, best = counts.get(item.label, (0, 0.0))
        counts[item.label] = (count + 1, max(best, item.confidence))
    summary = ", ".join(
        f"{label} ({count}; best confidence {confidence:.0%})"
        for label, (count, confidence) in sorted(counts.items())
    )
    return "Current camera detections: " + summary + "."


@dataclass(frozen=True)
class CameraIntrinsics:
    """Pinhole camera calibration in pixel units."""
    fx: float
    fy: float
    cx: float
    cy: float

    def __post_init__(self) -> None:
        values = (self.fx, self.fy, self.cx, self.cy)
        if not all(math.isfinite(value) for value in values):
            raise ValueError("Camera intrinsics must be finite.")
        if self.fx <= 0 or self.fy <= 0:
            raise ValueError("Camera focal lengths must be positive.")


@dataclass(frozen=True)
class SpatialEstimate:
    """A camera-relative 3D point derived from calibrated pixels and measured depth.

    Coordinates use the camera convention: +X right, +Y down, +Z forward.
    This is not a world pose and is not an authorization for robot motion.
    """
    position_camera_m: tuple[float, float, float]
    depth_source: str

    def __post_init__(self) -> None:
        if len(self.position_camera_m) != 3 or not all(
            math.isfinite(value) for value in self.position_camera_m
        ):
            raise ValueError("Camera-relative position must contain three finite values.")
        if self.position_camera_m[2] <= 0:
            raise ValueError("Camera-relative depth must be positive.")
        if not self.depth_source.strip():
            raise ValueError("A depth source must be identified.")


def estimate_camera_position(
    center_xy: tuple[float, float] | None,
    depth_m: float | None,
    intrinsics: CameraIntrinsics | None,
    *,
    depth_source: str | None = None,
) -> SpatialEstimate | None:
    """Project a pixel center into camera coordinates only with real depth/calibration.

    Returns None when any required measurement is missing. A monocular 2D
    detector alone cannot supply metric depth.
    """
    if center_xy is None or depth_m is None or intrinsics is None or not depth_source:
        return None
    if len(center_xy) != 2 or not all(math.isfinite(value) for value in center_xy):
        raise ValueError("Pixel center must contain two finite coordinates.")
    if not math.isfinite(depth_m) or depth_m <= 0:
        raise ValueError("Measured depth must be finite and positive.")
    x_px, y_px = center_xy
    z_m = depth_m
    return SpatialEstimate(
        position_camera_m=(
            (x_px - intrinsics.cx) * z_m / intrinsics.fx,
            (y_px - intrinsics.cy) * z_m / intrinsics.fy,
            z_m,
        ),
        depth_source=depth_source,
    )

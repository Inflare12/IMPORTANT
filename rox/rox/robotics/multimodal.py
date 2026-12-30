"""Modular speech, perception, and task-routing contracts for ROX.

Hardware and model backends are injected. This module deliberately does not claim
that a text command or detector is trained merely because an adapter is present.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True)
class DetectedObject:
    label: str
    confidence: float
    center_xy: tuple[float, float] | None = None
    distance_m: float | None = None

    def __post_init__(self) -> None:
        if not self.label.strip():
            raise ValueError("Detected object label cannot be empty.")
        if not 0.0 <= self.confidence <= 1.0:
            raise ValueError("Detection confidence must be between 0 and 1.")
        if self.distance_m is not None and self.distance_m < 0:
            raise ValueError("Object distance cannot be negative.")


@dataclass(frozen=True)
class PerceptionFrame:
    timestamp: float
    source: str
    objects: tuple[DetectedObject, ...] = ()
    health: str = "ok"


@dataclass(frozen=True)
class SpeechResult:
    text: str
    confidence: float | None = None
    language: str = "en"


@dataclass(frozen=True)
class TaskRequest:
    task: str
    target: str | None = None
    destination: str | None = None
    source: str = "text"
    confidence: float = 1.0
    metadata: dict[str, Any] = field(default_factory=dict)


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
    ) -> None:
        if not 0.0 <= minimum_detection_confidence <= 1.0:
            raise ValueError("Detection confidence threshold must be in [0, 1].")
        self.router = router or CommandRouter()
        self.minimum_detection_confidence = minimum_detection_confidence

    def from_speech(self, result: SpeechResult) -> TaskRequest:
        return self.router.parse(result.text, source="speech")

    def grounded_objects(self, frame: PerceptionFrame) -> tuple[DetectedObject, ...]:
        if frame.health != "ok":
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
        return f"I detect a {best.label} with {best.confidence:.0%} confidence in the current camera frame."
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

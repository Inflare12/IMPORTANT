import pytest

from rox.robotics.multimodal import (
    CommandRouter, DetectedObject, PerceptionFrame, SpeechResult, TaskCoordinator,
)


def test_speech_command_routes_to_task():
    request = TaskCoordinator().from_speech(SpeechResult("Please bring the bottle"))
    assert request.task == "deliver"
    assert request.target == "the bottle"
    assert request.source == "speech"


def test_unknown_command_requests_clarification():
    request = CommandRouter().parse("do the complicated thing")
    assert request.task == "clarify"
    assert request.confidence == 0.0


def test_perception_filters_low_confidence_and_resolves_target():
    coordinator = TaskCoordinator(minimum_detection_confidence=0.6)
    frame = PerceptionFrame(
        timestamp=1.0,
        source="simulated_camera",
        objects=(
            DetectedObject("bottle", 0.9, distance_m=0.8),
            DetectedObject("cup", 0.2),
        ),
    )
    request = CommandRouter().parse("pick up bottle")
    found = coordinator.resolve_target(request, frame)
    assert found is not None and found.label == "bottle"
    assert len(coordinator.grounded_objects(frame)) == 1


def test_unhealthy_camera_frame_is_not_used():
    coordinator = TaskCoordinator()
    frame = PerceptionFrame(timestamp=1.0, source="camera", health="stale")
    assert coordinator.grounded_objects(frame) == ()


def test_invalid_detection_confidence_is_rejected():
    with pytest.raises(ValueError):
        DetectedObject("cup", 1.5)

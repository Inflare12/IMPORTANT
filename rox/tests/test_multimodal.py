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
    coordinator = TaskCoordinator(minimum_detection_confidence=0.6, clock=lambda: 1.0)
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


@pytest.mark.parametrize("confidence", [float("nan"), float("inf"), -0.1, 1.1, True])
def test_detection_rejects_non_finite_or_invalid_confidence(confidence):
    with pytest.raises(ValueError):
        DetectedObject("cup", confidence)


@pytest.mark.parametrize("distance", [float("nan"), float("inf"), -0.1])
def test_detection_rejects_invalid_distance(distance):
    with pytest.raises(ValueError):
        DetectedObject("cup", 0.9, distance_m=distance)


def test_detection_rejects_invalid_pixel_geometry():
    with pytest.raises(ValueError):
        DetectedObject("cup", 0.9, center_xy=(float("nan"), 10.0))
    with pytest.raises(ValueError):
        DetectedObject("cup", 0.9, bbox_xyxy=(10.0, 10.0, 2.0, 20.0))


def test_perception_frame_rejects_invalid_timestamp_and_image_size():
    with pytest.raises(ValueError):
        PerceptionFrame(float("nan"), "camera")
    with pytest.raises(ValueError):
        PerceptionFrame(1.0, "camera", image_size=(640, 0))


def test_speech_confidence_is_preserved_and_low_confidence_requests_clarification():
    coordinator = TaskCoordinator(minimum_speech_confidence=0.7)
    accepted = coordinator.from_speech(SpeechResult("move forward", confidence=0.9))
    rejected = coordinator.from_speech(SpeechResult("move forward", confidence=0.3))
    assert accepted.task == "clarify" or accepted.task == "move"
    assert accepted.confidence == pytest.approx(0.9)
    assert rejected.task == "clarify"
    assert rejected.confidence == pytest.approx(0.3)


def test_speech_result_rejects_invalid_confidence():
    with pytest.raises(ValueError):
        SpeechResult("move forward", confidence=float("nan"))


def test_task_coordinator_rejects_stale_and_future_perception_frames():
    coordinator = TaskCoordinator(clock=lambda: 10.0, max_perception_age_s=0.5)
    stale = PerceptionFrame(
        timestamp=9.0, source="camera",
        objects=(DetectedObject("bottle", 0.99),),
    )
    future = PerceptionFrame(
        timestamp=10.1, source="camera",
        objects=(DetectedObject("bottle", 0.99),),
    )
    assert coordinator.grounded_objects(stale) == ()
    assert coordinator.grounded_objects(future) == ()


def test_task_coordinator_accepts_fresh_perception_frame():
    coordinator = TaskCoordinator(clock=lambda: 10.2, max_perception_age_s=0.5)
    frame = PerceptionFrame(
        timestamp=10.0, source="camera",
        objects=(DetectedObject("bottle", 0.99),),
    )
    assert len(coordinator.grounded_objects(frame)) == 1

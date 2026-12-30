from __future__ import annotations

import pytest

from rox.robotics.multimodal import DetectedObject, PerceptionFrame, describe_perception


def test_reports_only_objects_above_confidence_threshold() -> None:
    frame = PerceptionFrame(
        timestamp=1.0,
        source="ultralytics",
        objects=(
            DetectedObject("cup", 0.91),
            DetectedObject("bottle", 0.42),
        ),
    )
    report = describe_perception(frame)
    assert "cup" in report
    assert "bottle" not in report


def test_reports_empty_frame_without_inventing_objects() -> None:
    frame = PerceptionFrame(timestamp=1.0, source="ultralytics", objects=())
    assert "no objects" in describe_perception(frame).lower()


def test_target_lookup_is_case_insensitive() -> None:
    frame = PerceptionFrame(
        timestamp=1.0,
        source="ultralytics",
        objects=(DetectedObject("Bottle", 0.88),),
    )
    assert "Bottle" in describe_perception(frame, target="bottle")


def test_missing_target_is_reported_as_not_detected() -> None:
    frame = PerceptionFrame(
        timestamp=1.0,
        source="ultralytics",
        objects=(DetectedObject("cup", 0.88),),
    )
    assert "cannot detect a bottle" in describe_perception(frame, target="bottle")


def test_unhealthy_camera_frame_fails_closed() -> None:
    frame = PerceptionFrame(
        timestamp=1.0,
        source="ultralytics",
        objects=(DetectedObject("cup", 0.99),),
        health="error",
    )
    assert "unhealthy" in describe_perception(frame).lower()


def test_invalid_confidence_threshold_is_rejected() -> None:
    frame = PerceptionFrame(timestamp=1.0, source="test")
    with pytest.raises(ValueError):
        describe_perception(frame, minimum_confidence=1.1)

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

 
def test_object_lookup_reports_coarse_image_region_not_world_position() -> None:
    frame = PerceptionFrame(
        timestamp=1.0,
        source="ultralytics",
        objects=(DetectedObject("cup", 0.9, center_xy=(20.0, 20.0), bbox_xyxy=(5.0, 5.0, 35.0, 35.0)),),
        image_size=(300, 300),
    )
    report = describe_perception(frame, target="cup")
    assert "top-left" in report
    assert "world coordinate" not in report.lower()


def test_object_lookup_omits_region_when_image_size_is_unknown() -> None:
    frame = PerceptionFrame(
        timestamp=1.0,
        source="ultralytics",
        objects=(DetectedObject("cup", 0.9, center_xy=(20.0, 20.0)),),
    )
    assert "top-left" not in describe_perception(frame, target="cup")


def test_invalid_bounding_box_is_rejected() -> None:
    with pytest.raises(ValueError):
        DetectedObject("cup", 0.9, bbox_xyxy=(5.0, 5.0, 2.0, 2.0))



def test_calibrated_depth_projects_pixel_to_camera_coordinates() -> None:
    from rox.robotics.multimodal import CameraIntrinsics, estimate_camera_position

    estimate = estimate_camera_position(
        (350.0, 250.0),
        2.0,
        CameraIntrinsics(fx=100.0, fy=100.0, cx=300.0, cy=200.0),
        depth_source="simulated_depth",
    )
    assert estimate is not None
    assert estimate.position_camera_m == (1.0, 1.0, 2.0)
    assert estimate.depth_source == "simulated_depth"


def test_spatial_estimate_fails_closed_without_depth_or_calibration() -> None:
    from rox.robotics.multimodal import CameraIntrinsics, estimate_camera_position

    intrinsics = CameraIntrinsics(fx=100.0, fy=100.0, cx=50.0, cy=50.0)
    assert estimate_camera_position((50.0, 50.0), None, intrinsics, depth_source="sensor") is None
    assert estimate_camera_position((50.0, 50.0), 1.0, None, depth_source="sensor") is None
    assert estimate_camera_position((50.0, 50.0), 1.0, intrinsics) is None


def test_camera_intrinsics_reject_invalid_focal_length() -> None:
    from rox.robotics.multimodal import CameraIntrinsics

    with pytest.raises(ValueError):
        CameraIntrinsics(fx=0.0, fy=100.0, cx=50.0, cy=50.0)


def test_spatial_estimate_rejects_invalid_depth() -> None:
    from rox.robotics.multimodal import CameraIntrinsics, estimate_camera_position

    intrinsics = CameraIntrinsics(fx=100.0, fy=100.0, cx=50.0, cy=50.0)
    with pytest.raises(ValueError):
        estimate_camera_position((50.0, 50.0), 0.0, intrinsics, depth_source="sensor")

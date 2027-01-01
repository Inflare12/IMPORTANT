from pathlib import Path

from .training_readiness import audit_training_sources


def test_current_training_contract_is_rejected_until_camera_observations_are_shared():
    root = Path(__file__).resolve().parents[2]
    report = audit_training_sources(root)
    assert not report.ready
    assert any("privileged simulator position" in issue for issue in report.blockers)
    assert any("camera viewports" in issue for issue in report.blockers)


def test_readiness_report_is_explicit_about_blockers():
    root = Path(__file__).resolve().parents[2]
    report = audit_training_sources(root)
    assert report.blockers
    assert report.ready is False

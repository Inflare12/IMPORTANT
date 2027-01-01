from pathlib import Path

from .training_readiness import audit_training_sources


def test_training_uses_camera_pixels_and_deployment_sensor_contract():
    root = Path(__file__).resolve().parents[2]
    robotics = root / "rox" / "robotics_sim"
    agent = (robotics / "agent.gd").read_text(encoding="utf-8")
    policy = (robotics / "policy.py").read_text(encoding="utf-8")
    assert '"_vision2d"' in agent
    assert "_camera_policy_image(camera)" in agent
    assert "coordinator.vision.policy_observation()" in policy
    report = audit_training_sources(root)
    assert any("smoke test has not been run" in issue for issue in report.blockers)


def test_readiness_remains_blocked_without_real_renderer_evidence():
    root = Path(__file__).resolve().parents[2]
    report = audit_training_sources(root)
    assert not report.ready
    assert any("real Godot renderer" in issue for issue in report.blockers)

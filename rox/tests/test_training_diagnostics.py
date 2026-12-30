from rox.robotics.training_diagnostics import TrainingDiagnostics


def test_diagnostics_round_trip_and_failure_summary(tmp_path):
    log = TrainingDiagnostics(tmp_path / "run" / "events.jsonl")
    log.record("vision", "frame_processed", details={"detections": 2})
    log.record("navigation", "collision_guard_triggered", severity="error", task_id="nav-1")
    summary = log.summary()
    assert summary["total_events"] == 2
    assert summary["by_subsystem"] == {"vision": 1, "navigation": 1}
    assert summary["failures"][0]["task_id"] == "nav-1"


def test_invalid_severity_is_rejected(tmp_path):
    log = TrainingDiagnostics(tmp_path / "events.jsonl")
    try:
        log.record("speech", "bad", severity="fatal")
    except ValueError:
        pass
    else:
        raise AssertionError("invalid severity was accepted")

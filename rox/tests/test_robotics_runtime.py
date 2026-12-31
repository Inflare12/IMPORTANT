from pathlib import Path

import pytest

from rox.robotics.calibration import CalibrationStore
from rox.robotics.contracts import JointLimit, RobotCommand
from rox.robotics.episodes import EpisodeRecorder, EpisodeReplay, audit_episode
from rox.robotics.safety import SafetyState, SafetySupervisor
from rox.robotics.telemetry import TelemetryRegistry


class FakeClock:
    def __init__(self):
        self.value = 10.0

    def __call__(self):
        return self.value


def test_safety_requires_operator_deadman_and_joint_limits():
    safety = SafetySupervisor({"shoulder": JointLimit(-1.0, 1.0)})
    with pytest.raises(PermissionError):
        safety.validate(RobotCommand(joints={"shoulder": 0.2}, deadman=True))
    safety.arm(operator_confirmed=True)
    with pytest.raises(PermissionError):
        safety.validate(RobotCommand(joints={"shoulder": 0.2}))
    with pytest.raises(ValueError):
        safety.validate(RobotCommand(joints={"shoulder": 2.0}, deadman=True))
    safety.validate(RobotCommand(joints={"shoulder": 0.2}, deadman=True))


def test_estop_latches_until_confirmed_reset():
    safety = SafetySupervisor()
    safety.arm(operator_confirmed=True)
    safety.emergency_stop("test")
    assert safety.state is SafetyState.ESTOP
    with pytest.raises(PermissionError):
        safety.arm(operator_confirmed=True)
    safety.reset_estop(operator_confirmed=True)
    assert safety.state is SafetyState.DISARMED


def test_watchdog_latches_estop():
    clock = FakeClock()
    safety = SafetySupervisor(clock=clock)
    safety.arm(operator_confirmed=True)
    clock.value += 2.0
    assert safety.watchdog_expired(1.0)
    assert safety.state is SafetyState.ESTOP


def test_telemetry_marks_missing_and_stale_unhealthy():
    clock = FakeClock()
    telemetry = TelemetryRegistry(clock=clock)
    assert not telemetry.status("imu", max_age_s=1.0).healthy
    telemetry.update("imu", {"yaw": 0.2})
    assert telemetry.status("imu", max_age_s=1.0).healthy
    clock.value += 2.0
    assert not telemetry.status("imu", max_age_s=1.0).healthy


def test_calibration_round_trip(tmp_path: Path):
    store = CalibrationStore(tmp_path / "calibration.json")
    data = {"shoulder": {"zero": 0, "scale": 1, "minimum": -1, "maximum": 1}}
    store.save(data)
    assert store.load()["shoulder"]["scale"] == 1.0


def test_episode_record_and_audit(tmp_path: Path):
    recorder = EpisodeRecorder(tmp_path / "dataset")
    episode_id = recorder.start(task="move cube", robot_id="rox-sim", scene="test", features={})
    recorder.record(observation={"joint": 0.1}, action={"joint": 0.2})
    result = recorder.finish(outcome="success")
    assert result["episode_id"] == episode_id
    audit = audit_episode(tmp_path / "dataset" / episode_id)
    assert audit["valid"]
    assert audit["frames"] == 1
    frames = list(EpisodeReplay(tmp_path / "dataset" / episode_id))
    assert frames[0]["action"] == {"joint": 0.2}
    import json
    metadata = json.loads((tmp_path / "dataset" / episode_id / "metadata.json").read_text())
    assert metadata["outcome"] == "success"
    assert metadata["frame_count"] == 1


def test_controller_stop_failure_latches_estop():
    from rox.robotics.controller import RobotController

    class BrokenSink:
        def send(self, command):
            return {}
        def stop(self):
            raise OSError("transport lost")

    safety = SafetySupervisor()
    safety.arm(operator_confirmed=True)
    controller = RobotController(BrokenSink(), safety)
    with pytest.raises(OSError):
        controller.stop()
    assert safety.state is SafetyState.ESTOP


@pytest.mark.parametrize("limit", [float("nan"), float("inf"), 0.0, -0.1, True])
def test_safety_supervisor_rejects_invalid_motion_limits(limit):
    with pytest.raises(ValueError):
        SafetySupervisor(max_base_component=limit)


def test_safety_supervisor_does_not_arm_when_clock_is_invalid():
    clock = FakeClock()
    clock.value = float("nan")
    safety = SafetySupervisor(clock=clock)
    with pytest.raises(RuntimeError):
        safety.arm(operator_confirmed=True)
    assert safety.state is SafetyState.ESTOP


def test_safety_watchdog_fails_closed_when_clock_moves_backwards():
    clock = FakeClock()
    safety = SafetySupervisor(clock=clock)
    safety.arm(operator_confirmed=True)
    clock.value -= 1.0
    assert safety.watchdog_expired(1.0)
    assert safety.state is SafetyState.ESTOP


def test_safety_watchdog_rejects_non_finite_timeout():
    safety = SafetySupervisor()
    for timeout in (float("nan"), float("inf"), 0.0, True):
        with pytest.raises(ValueError):
            safety.watchdog_expired(timeout)


def test_safety_watchdog_refresh_requires_armed_state():
    safety = SafetySupervisor()
    with pytest.raises(PermissionError):
        safety.note_command()


def test_controller_stops_sink_when_watchdog_refresh_fails():
    from rox.robotics.controller import RobotController

    class RecordingSink:
        def __init__(self):
            self.stops = 0
        def send(self, command):
            return {"accepted": True}
        def stop(self):
            self.stops += 1

    clock = FakeClock()
    safety = SafetySupervisor(clock=clock)
    safety.arm(operator_confirmed=True)
    sink = RecordingSink()
    controller = RobotController(sink, safety)
    clock.value -= 1.0
    with pytest.raises(RuntimeError, match="clock moved backwards"):
        controller.send(RobotCommand(base={"forward": 0.1}, deadman=True))
    assert sink.stops == 1
    assert safety.state is SafetyState.ESTOP


def test_controller_watchdog_stops_sink_when_clock_fails():
    from rox.robotics.controller import RobotController

    class RecordingSink:
        def __init__(self):
            self.stops = 0
        def send(self, command):
            return {}
        def stop(self):
            self.stops += 1

    clock = FakeClock()
    safety = SafetySupervisor(clock=clock)
    safety.arm(operator_confirmed=True)
    sink = RecordingSink()
    controller = RobotController(sink, safety)
    clock.value = float("nan")
    with pytest.raises(RuntimeError, match="non-finite timestamp"):
        controller.check_watchdog(1.0)
    assert sink.stops == 1
    assert safety.state is SafetyState.ESTOP

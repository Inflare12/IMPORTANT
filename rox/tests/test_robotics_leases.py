from rox.robotics.contracts import JointLimit, RobotCommand
from rox.robotics.controller import RobotController
from rox.robotics.leases import ControlLeaseManager
from rox.robotics.runtime import RobotRuntime
from rox.robotics.safety import SafetySupervisor, SafetyState
from rox.robotics.telemetry import TelemetryRegistry


class Clock:
    def __init__(self):
        self.now = 1.0

    def __call__(self):
        return self.now


class Sink:
    def __init__(self):
        self.commands = []
        self.stops = 0

    def send(self, command):
        self.commands.append(command)
        return {"accepted": True}

    def stop(self):
        self.stops += 1


def test_expired_lease_cannot_be_refreshed_or_reused():
    clock = Clock()
    leases = ControlLeaseManager(clock=clock)
    lease = leases.acquire("operator", ttl_s=0.2)
    clock.now += 0.21
    assert not leases.valid(lease.token)
    try:
        leases.refresh(lease.token, ttl_s=0.2)
    except PermissionError:
        pass
    else:
        raise AssertionError("An expired lease must not be renewable")


def test_runtime_requires_lease_and_stops_on_release():
    sink = Sink()
    safety = SafetySupervisor({"shoulder": JointLimit(-1, 1)})
    runtime = RobotRuntime(RobotController(sink, safety))
    runtime.arm(operator_confirmed=True)
    command = RobotCommand(joints={"shoulder": 0.1}, deadman=True)
    try:
        runtime.command("not-a-lease", command)
    except PermissionError:
        pass
    else:
        raise AssertionError("Command without a lease must be rejected")
    assert sink.stops == 1
    assert safety.state is SafetyState.DISARMED

    runtime.arm(operator_confirmed=True)
    lease = runtime.acquire_control("teleop")
    assert runtime.command(lease.token, command) == {"accepted": True}
    assert runtime.release_control(lease.token)
    assert sink.stops == 2
    assert safety.state is SafetyState.DISARMED


def test_runtime_tick_stops_when_control_lease_expires():
    clock = Clock()
    sink = Sink()
    safety = SafetySupervisor({"shoulder": JointLimit(-1, 1)}, clock=clock)
    leases = ControlLeaseManager(clock=clock)
    runtime = RobotRuntime(RobotController(sink, safety), leases=leases)
    runtime.arm(operator_confirmed=True)
    lease = runtime.acquire_control("policy", ttl_s=0.2)
    clock.now += 0.21
    assert runtime.tick() == "control_lease_expired"
    assert sink.stops == 1
    assert safety.state is SafetyState.DISARMED
    assert not leases.valid(lease.token)


def test_estop_remains_latched_after_normal_stop():
    sink = Sink()
    safety = SafetySupervisor()
    safety.arm(operator_confirmed=True)
    controller = RobotController(sink, safety)
    controller.emergency_stop("test")
    controller.stop()
    assert safety.state is SafetyState.ESTOP


def test_lease_rejects_non_finite_duration():
    leases = ControlLeaseManager()
    for duration in (float("nan"), float("inf"), float("-inf")):
        try:
            leases.acquire("operator", ttl_s=duration)
        except ValueError:
            pass
        else:
            raise AssertionError("Non-finite lease duration must be rejected")


def test_control_lease_clock_fault_clears_active_lease():
    clock = Clock()
    leases = ControlLeaseManager(clock=clock)
    lease = leases.acquire("operator", ttl_s=0.5)
    clock.now = float("nan")
    try:
        leases.valid(lease.token)
    except RuntimeError as exc:
        assert "invalid value" in str(exc)
    else:
        raise AssertionError("Invalid lease clock must fail closed")
    clock.now = 1.0
    assert not leases.valid(lease.token)


def test_control_lease_clock_reversal_clears_active_lease():
    clock = Clock()
    leases = ControlLeaseManager(clock=clock)
    lease = leases.acquire("operator", ttl_s=0.5)
    clock.now -= 1.0
    try:
        leases.valid(lease.token)
    except RuntimeError as exc:
        assert "moved backwards" in str(exc)
    else:
        raise AssertionError("Backwards lease clock must fail closed")
    clock.now = 1.0
    assert not leases.valid(lease.token)


def test_runtime_tick_stops_when_control_lease_clock_fails():
    clock = Clock()
    sink = Sink()
    safety = SafetySupervisor({"shoulder": JointLimit(-1, 1)})
    leases = ControlLeaseManager(clock=clock)
    runtime = RobotRuntime(RobotController(sink, safety), leases=leases)
    runtime.arm(operator_confirmed=True)
    runtime.acquire_control("policy", ttl_s=0.5)
    clock.now = float("nan")
    assert runtime.tick() == "control_lease_clock_fault"
    assert sink.stops == 1
    assert safety.state is SafetyState.DISARMED


def test_runtime_stops_when_required_sensor_is_missing_or_stale():
    clock = Clock()
    sink = Sink()
    safety = SafetySupervisor({"shoulder": JointLimit(-1, 1)})
    leases = ControlLeaseManager(clock=clock)
    telemetry = TelemetryRegistry(clock=clock)
    runtime = RobotRuntime(
        RobotController(sink, safety),
        leases=leases,
        telemetry=telemetry,
        required_sensor_freshness={"lidar": 0.5},
    )
    runtime.arm(operator_confirmed=True)
    runtime.acquire_control("navigation", ttl_s=1.5)
    assert runtime.tick() == "sensor_unhealthy:lidar"
    assert sink.stops == 1
    assert safety.state is SafetyState.DISARMED

    runtime.arm(operator_confirmed=True)
    runtime.acquire_control("navigation", ttl_s=1.5)
    telemetry.update("lidar", {"sequence": 1})
    assert runtime.tick() == "ok"
    clock.now += 0.6
    assert runtime.tick() == "sensor_unhealthy:lidar"
    assert sink.stops == 2
    assert safety.state is SafetyState.DISARMED

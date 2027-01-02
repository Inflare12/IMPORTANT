"""Opt-in integration tests against a real Godot process."""
import os
from pathlib import Path
import subprocess
import socket
import time

import pytest

from .client import SimulationClient

PROJECT = Path(__file__).resolve().parents[1]
GODOT = os.getenv("ROX_GODOT_BIN")
pytestmark = pytest.mark.skipif(not GODOT, reason="Set ROX_GODOT_BIN to run Godot integration tests")


@pytest.fixture
def sim():
    # Give every test process its own port; a stale Godot instance must not
    # make the fixture silently connect to the wrong simulator.
    with socket.socket() as reservation:
        reservation.bind(("127.0.0.1", 0))
        port = reservation.getsockname()[1]
    process = subprocess.Popen([
        GODOT, "--headless", "--path", str(PROJECT), "--", f"--rox-port={port}"
    ])
    client = None
    try:
        for _ in range(100):
            if process.poll() is not None:
                raise RuntimeError(
                    f"Godot exited during startup with code {process.returncode}; "
                    "check the GDScript parse/runtime errors above."
                )
            candidate = None
            try:
                candidate = SimulationClient(port, timeout=0.5)
                candidate.request("state")
                client = candidate
                break
            except (OSError, ValueError):
                if candidate is not None:
                    candidate.close()
                time.sleep(0.1)
        if client is None:
            raise RuntimeError("Godot did not expose a responsive simulation command server.")
        yield client
    finally:
        if client:
            client.close()
        if process.poll() is None:
            process.terminate()
        try:
            process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)


def test_independent_arms_and_limits(sim):
    initial = sim.request("state")["joints"]
    for arm in ("left", "right", "lower"):
        assert sim.request("command", joints={arm + "_shoulder": 0.35})["accepted"]
    time.sleep(0.35)
    state = sim.request("state")
    for arm in ("left", "right", "lower"):
        assert state["joints"][arm + "_shoulder"] > initial[arm + "_shoulder"] + 0.03
    assert not sim.request("command", joints={"left_elbow": 100})["accepted"]
    assert not sim.request("command", base={"forward": 3})["accepted"]
    assert sim.request("stop")["stopped"]


def test_ik_and_torso(sim):
    state = sim.request("state")
    tip = state["effectors"]["lower"]
    result = sim.request("ik", arm="lower", target=tip)["joints"]
    assert result
    command = sim.request("command", joints={"torso": 0.25})
    assert command["accepted"]
    commanded = sim.request("state")
    assert commanded["targets"]["torso"] == pytest.approx(0.25)
    time.sleep(0.4)
    state = sim.request("state")
    torso_angle = state["joints"]["torso"]
    assert torso_angle > 0.03, (
        f"torso did not reach the 0.03 rad test threshold: angle={torso_angle:.6f}, "
        f"blocked={state.get('blocked', [])!r}, stopped={state.get('stopped')!r}, "
        f"command={command!r}"
    )


@pytest.mark.parametrize("arm,target", [
    ("left", [-.95, 1.55, .63]), ("right", [-.95, 1.55, -.63]),
    ("lower", [-.95, 0, -.292]),
])
def test_fk_ik_roundtrip(sim, arm, target):
    import numpy as np
    joints = sim.request("ik", arm=arm, target=target)["joints"]
    assert joints
    actual = sim.request("fk", arm=arm, joints=joints)["target"]
    assert np.linalg.norm(np.array(actual)-target) < .005


def test_chassis_drive_and_watchdog(sim):
    start = sim.request("state")["position"]
    for _ in range(8):
        assert sim.request("command", base={"forward": 0.2})["accepted"]
        time.sleep(0.12)
    end = sim.request("state")["position"]
    assert end[0] < start[0] - 0.04
    time.sleep(0.7)
    assert sim.request("state")["stopped"]


def test_arm_only_command_clears_previous_wheel_targets(sim):
    assert sim.request("command", base={"forward": 0.2})["accepted"]
    moving = sim.request("state")["wheel_targets"]
    assert all(abs(value) > 0.1 for value in moving.values())
    assert sim.request("command", joints={"torso": 0.1})["accepted"]
    stopped = sim.request("state")["wheel_targets"]
    assert all(value == pytest.approx(0.0) for value in stopped.values())


@pytest.mark.parametrize("yaw,expected_sign", [(0.2, 1), (-0.2, -1)])
def test_authored_front_rear_steering_pivots_turn_in_requested_direction(sim, yaw, expected_sign):
    start = sim.request("state")
    start_basis_x = start["basis"][0]
    start_yaw = __import__("math").atan2(-start_basis_x[2], start_basis_x[0])

    for _ in range(8):
        result = sim.request("command", base={"yaw": yaw})
        assert result["accepted"]
        state = sim.request("state")
        steering = state["targets"]
        assert steering["steer_front"] * expected_sign > 0.05
        assert steering["steer_rear"] * expected_sign < -0.05
        assert all(abs(value) > 0.1 for value in state["wheel_targets"].values())
        time.sleep(0.12)

    end = sim.request("state")
    end_basis_x = end["basis"][0]
    end_yaw = __import__("math").atan2(-end_basis_x[2], end_basis_x[0])
    delta = __import__("math").atan2(
        __import__("math").sin(end_yaw - start_yaw),
        __import__("math").cos(end_yaw - start_yaw),
    )
    assert delta * expected_sign > 0.02, (
        f"requested yaw={yaw} but chassis rotated by {delta:.5f} rad; "
        f"measured steering={{'front': {end['joints']['steer_front']:.5f}, "
        f"'rear': {end['joints']['steer_rear']:.5f}}}; "
        f"targets={{'front': {end['targets']['steer_front']:.5f}, "
        f"'rear': {end['targets']['steer_rear']:.5f}}}; "
        f"wheel_targets={end['wheel_targets']!r}; blocked={end.get('blocked', [])!r}"
    )
    measured = end["joints"]
    assert measured["steer_front"] * expected_sign > 0.05
    assert measured["steer_rear"] * expected_sign < -0.05


def test_four_wheel_steering_uses_authored_pivot_geometry(sim):
    result = sim.request("command", base={"forward": 0.2, "yaw": 0.2})
    assert result["accepted"]
    state = sim.request("state")
    steering = state["targets"]
    targets = state["wheel_targets"]
    assert steering["steer_front"] > 0.05
    assert steering["steer_rear"] < -0.05
    assert targets["FL"] < targets["FR"]
    assert targets["BL"] < targets["BR"]
    assert all(value > 0.0 for value in targets.values())


def test_estop_latches(sim):
    assert sim.request("estop")["estop"]
    assert not sim.request("command", joints={"torso": .1})["accepted"]
    assert not sim.request("reset_estop")["reset"]
    assert sim.request("reset_estop", operator_confirmed=True)["reset"]
    assert sim.request("state")["estop"] is False


def test_chassis_blocks_before_obstacle():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    process = subprocess.Popen([GODOT, "--headless", "--path", str(PROJECT), "--",
                                f"--rox-port={port}", "--rox-scenario=blocked"], stdout=subprocess.DEVNULL)
    client = None
    try:
        for _ in range(100):
            try:
                client = SimulationClient(port)
                break
            except OSError:
                time.sleep(.1)
        assert client is not None
        blocked = False
        for _ in range(30):
            result = client.request("command", base={"forward": .2})
            assert result["accepted"]
            if result["base_blocked"]:
                blocked = True
                break
            time.sleep(.1)
        assert blocked
        assert client.request("state")["position"][0] > -.25
    finally:
        if client:
            client.close()
        process.terminate()
        process.wait(timeout=10)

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

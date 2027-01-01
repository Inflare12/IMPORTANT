"""Physical upper-arm grasp tests using raised fixtures in the same robot scene."""
import os
from pathlib import Path
import socket
import subprocess
import time

import numpy as np
import pytest

from .client import SimulationClient

GODOT = os.getenv("ROX_GODOT_BIN")
pytestmark = pytest.mark.skipif(not GODOT, reason="Set ROX_GODOT_BIN to run Godot integration tests")


@pytest.mark.parametrize("arm,z", [("left", .63), ("right", -.63)])
def test_upper_grasp_and_lift(arm, z):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    project = Path(__file__).resolve().parents[1]
    proc = subprocess.Popen([GODOT, "--headless", "--path", str(project), "--",
                             f"--rox-port={port}", f"--rox-scenario={arm}"], stdout=subprocess.DEVNULL)
    client = None
    try:
        for _ in range(100):
            try:
                client = SimulationClient(port)
                break
            except OSError:
                time.sleep(.1)
        assert client is not None
        def hold(joints, seconds=5):
            end = time.monotonic()+seconds
            while time.monotonic() < end:
                assert client.request("command", joints=joints, base={"forward": 0, "yaw": 0})["accepted"]
                state = client.request("state")
                if all(abs(state["joints"][k]-v) < .06 for k,v in joints.items() if "grip" not in k):
                    return
                time.sleep(.06)
            pytest.fail(f"{arm} motion blocked: {state['blocked']}, target={joints}, actual={state['joints']}")
        sign = 1 if arm == "left" else -1
        opened = {arm+"_grip1": -.8*sign, arm+"_grip2": .8*sign}
        target = np.array([-1.08, 1.548, z])
        for dx, dy in ((.15,.12),(.15,0),(.10,0),(.05,0),(0,0)):
            point = target + [dx,dy,0]
            ik = client.request("ik", arm=arm, target=point.tolist())["joints"]
            assert ik
            hold({**ik, **opened})
        closed = {arm+"_grip1": .55*sign, arm+"_grip2": -.55*sign}
        for _ in range(10):
            client.request("command", joints=closed)
            time.sleep(.08)
        for dy in (.05,.10,.15,.20):
            ik = client.request("ik", arm=arm, target=(target+[0,dy,0]).tolist())["joints"]
            assert ik
            hold({**ik, **closed})
        assert client.request("verify_lift")["lifted"]
    finally:
        if client:
            client.close()
        proc.terminate()
        proc.wait(timeout=10)

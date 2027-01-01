"""Opt-in rendered-camera and physical manipulation integration test."""
import os
from pathlib import Path
import socket
import subprocess
import time

import pytest

from .client import SimulationClient
from .control import Coordinator

GODOT = os.getenv("ROX_VISUAL_GODOT")
pytestmark = pytest.mark.skipif(not GODOT, reason="Set ROX_VISUAL_GODOT to a graphical Godot executable")


@pytest.mark.parametrize("task", ["pick", "place"])
def test_visual_manipulation(task):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    project = Path(__file__).resolve().parents[1]
    proc = subprocess.Popen([GODOT, "--path", str(project), "--rendering-method", "gl_compatibility",
                             "--", f"--rox-port={port}"], stdout=subprocess.DEVNULL)
    client = None
    try:
        for _ in range(150):
            if proc.poll() is not None:
                pytest.fail("Godot exited during startup.")
            try:
                client = SimulationClient(port, timeout=30)
                break
            except OSError:
                time.sleep(.2)
        assert client is not None
        time.sleep(2)
        frames = [client.request("frame", camera=c) for c in ("top", "middle", "lower")]
        assert len({f["png"] for f in frames}) == 3
        assert [f["camera"] for f in frames] == ["top", "middle", "lower"]
        coordinator = Coordinator(client, execute=True)
        if task == "place":
            picked = coordinator.run("pick", timeout=55)
            assert picked["success"], picked
            assert picked["height_m"] > .20
        result = coordinator.run(task, timeout=55)
        assert result["success"], result
        if task == "pick":
            assert result["height_m"] > .20
    finally:
        if client:
            client.close()
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=10)

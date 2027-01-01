"""Opt-in real YOLO inference on the three rendered ROX cameras."""
import os
from pathlib import Path
import socket
import subprocess
import time

import pytest

from .client import SimulationClient
from .perception import Perception

GODOT = os.getenv("ROX_VISUAL_GODOT")
MODEL = Path(__file__).parent / "models/yolov8n.pt"
pytestmark = pytest.mark.skipif(not GODOT or not MODEL.is_file(),
                                reason="Requires graphical Godot and local YOLO weights")


def test_real_yolo_camera_inference():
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
        vision = Perception(client)
        results = vision.semantic_scene()
        assert isinstance(results, list)
        assert vision.semantic_detector.model.predictor is not None
        assert all(r["camera"] in ("top", "middle", "lower") for r in results)
    finally:
        if client:
            client.close()
        if proc.poll() is None:
            proc.terminate()
            proc.wait(timeout=10)

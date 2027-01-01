"""Start an isolated graphical ROX simulation and its assistant."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import socket
import subprocess
import sys
import time

PROJECT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--godot", default=os.getenv("ROX_GODOT_BIN", "godot"))
    args, assistant_args = parser.parse_known_args()
    with socket.socket() as reservation:
        reservation.bind(("127.0.0.1", 0))
        port = reservation.getsockname()[1]
    process = subprocess.Popen([args.godot, "--path", str(PROJECT), "--rendering-method",
                                "gl_compatibility", "--", f"--rox-port={port}"])
    try:
        for _ in range(150):
            if process.poll() is not None:
                raise RuntimeError("Godot exited during startup.")
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=.2):
                    break
            except OSError:
                time.sleep(.2)
        else:
            raise RuntimeError("Godot did not open its simulation port.")
        subprocess.run([sys.executable, "-m", "robotics_sim.assistant", "--port", str(port),
                        *assistant_args], cwd=PROJECT, check=True)
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


if __name__ == "__main__":
    main()

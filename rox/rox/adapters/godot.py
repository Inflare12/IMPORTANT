from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

from rox.adapters.base import AdapterStatus, SimulatorAdapter
from rox.adapters.bridge import JsonLineBridge


class GodotAdapter(SimulatorAdapter):
    """Godot workspace adapter with safe process lifecycle and scene operations."""

    name = "godot"

    def __init__(self, project_root: Path):
        self.project_root = project_root.resolve()
        self._connected = False
        self._process: subprocess.Popen[str] | None = None
        self.bridge = JsonLineBridge(os.environ.get("ROX_GODOT_BRIDGE_HOST", "127.0.0.1"), int(os.environ.get("ROX_GODOT_BRIDGE_PORT", "5127")))

    def connect(self) -> AdapterStatus:
        project_file = self.project_root / "project.godot"
        self._connected = project_file.is_file()
        details = f"Found {project_file.name}." if self._connected else "No project.godot found in the connected root."
        return AdapterStatus(self._connected, self.name, details)

    def disconnect(self) -> None:
        self.stop()
        self._connected = False

    def _binary(self) -> str:
        configured = os.environ.get("ROX_GODOT_BIN")
        binary = configured or shutil.which("godot") or shutil.which("godot4")
        if not binary:
            raise RuntimeError("Godot executable was not found. Install Godot or set ROX_GODOT_BIN.")
        return binary

    def inspect(self) -> dict[str, Any]:
        project_file = self.project_root / "project.godot"
        return {"adapter": self.name, "root": str(self.project_root), "project_file": str(project_file), "exists": project_file.is_file(), "godot_binary": shutil.which("godot") or shutil.which("godot4"), "running": self.is_running()}

    def install_bridge(self) -> Path:
        target = self.project_root / ".rox" / "rox_bridge.gd"
        target.parent.mkdir(parents=True, exist_ok=True)
        source = Path(__file__).resolve().parent.parent / "resources" / "godot" / "rox_bridge_v2.gd"
        if not source.is_file():
            raise FileNotFoundError("ROX Godot bridge v2 resource is missing.")
        target.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
        project = self.project_root / "project.godot"
        text = project.read_text(encoding="utf-8")
        if "[autoload]" not in text:
            text += "\n[autoload]\nRoxBridge=\"res://.rox/rox_bridge.gd\"\n"
        elif "RoxBridge=" not in text:
            text = text.replace("[autoload]", "[autoload]\nRoxBridge=\"res://.rox/rox_bridge.gd\"", 1)
        project.write_text(text, encoding="utf-8")
        return target

    def reset(self) -> None:
        response = self.bridge.request("reset")
        if not response.ok: raise RuntimeError(response.error or "Godot bridge reset failed.")

    def step(self) -> dict[str, Any]:
        response = self.bridge.request("step")
        if not response.ok: raise RuntimeError(response.error or "Godot bridge step failed.")
        return response.payload

    def start(self) -> None:
        if not self.connect().connected: raise RuntimeError("Cannot start Godot: project.godot was not found.")
        if self.is_running(): return
        self._process = subprocess.Popen([self._binary(), "--path", str(self.project_root)], cwd=self.project_root, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)

    def stop(self) -> None:
        process = self._process
        self._process = None
        if process is None: return
        if process.poll() is None:
            process.terminate()
            try: process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill(); process.wait(timeout=5)

    def observe(self) -> dict[str, Any]:
        try:
            response = self.bridge.request("observe")
            if response.ok: return response.payload
        except OSError: pass
        return {**self.inspect(), "return_code": self._process.poll() if self._process is not None else None}

    def state(self) -> dict[str, Any]:
        response = self.bridge.request("state")
        if not response.ok: return {"connected": self._connected, "running": self.is_running()}
        return response.payload

    def metrics(self) -> dict[str, float]:
        response = self.bridge.request("metrics")
        if not response.ok: raise RuntimeError(response.error or "Godot bridge returned no metrics.")
        return {str(k): float(v) for k, v in response.payload.items()}

    def run_experiment(self, config: dict[str, Any]) -> dict[str, Any]:
        response = self.bridge.request("run_experiment", config)
        if not response.ok: raise RuntimeError(response.error or "Godot experiment failed.")
        return response.payload

    def command(self, name: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        if not name.strip(): raise ValueError("Robot command name is required.")
        response = self.bridge.request("robot.command", {"name": name, "params": params or {}})
        if not response.ok: raise RuntimeError(response.error or "Godot robot command failed.")
        return response.payload

    def create_primitive(self, shape: str, name: str | None = None, position: list[float] | None = None, scale: list[float] | None = None, color: list[float] | None = None) -> dict[str, Any]:
        shape = shape.strip().lower()
        if shape not in {"box", "sphere", "cylinder", "capsule"}: raise ValueError("Supported primitive shapes: box, sphere, cylinder, capsule.")
        response = self.bridge.request("scene.create_primitive", {"shape": shape, "name": name or f"ROX_{shape}", "position": position or [0.0, 0.0, 0.0], "scale": scale or [1.0, 1.0, 1.0], "color": color or [0.35, 0.55, 0.95, 1.0]})
        if not response.ok: raise RuntimeError(response.error or "Godot primitive creation failed.")
        return response.payload

    def scene_nodes(self) -> dict[str, Any]:
        response = self.bridge.request("scene.nodes")
        if not response.ok: raise RuntimeError(response.error or "Godot scene inspection failed.")
        return response.payload

    def verify(self, requirements: dict[str, Any]) -> dict[str, Any]:
        if not requirements: raise ValueError("Verification requires at least one requirement.")
        response = self.bridge.request("verify", requirements)
        if not response.ok: raise RuntimeError(response.error or "Godot verification failed.")
        return response.payload

    def is_running(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def output(self) -> str:
        if self._process is None or self._process.stdout is None: return ""
        lines = []
        while True:
            line = self._process.stdout.readline()
            if not line: break
            lines.append(line.rstrip())
            if len(lines) >= 50: break
        return "\n".join(lines)

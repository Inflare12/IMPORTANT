from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Any

import gymnasium as gym
import numpy as np
from gymnasium import spaces


class GodotReachEnv(gym.Env):
    """Gymnasium environment backed by an isolated Godot ROX reach-task process."""

    metadata = {"render_modes": ["human"], "render_fps": 20}

    def __init__(
        self,
        project_path: Path,
        *,
        godot_binary: str = "godot",
        port: int = 5127,
        startup_timeout_s: float = 20.0,
        render_mode: str | None = None,
        dataset_root: Path | None = None,
    ) -> None:
        super().__init__()
        self.source_project = Path(project_path).expanduser().resolve()
        if not (self.source_project / "project.godot").is_file():
            raise FileNotFoundError(f"Godot training project not found: {self.source_project}")
        self.godot_binary = godot_binary
        self.port = int(port)
        if not 1024 <= self.port <= 65535:
            raise ValueError("Bridge port must be between 1024 and 65535.")
        self.startup_timeout_s = startup_timeout_s
        self.render_mode = render_mode
        self.dataset_root = Path(dataset_root).expanduser().resolve() if dataset_root is not None else None
        self._recorder = None
        self._last_observation: np.ndarray | None = None
        self.action_space = spaces.Box(low=-1.0, high=1.0, shape=(18,), dtype=np.float32)
        self.observation_space = spaces.Box(low=-1.0, high=1.0, shape=(30,), dtype=np.float32)
        self._workspace: tempfile.TemporaryDirectory[str] | None = None
        self._process: subprocess.Popen[str] | None = None
        self._request_id = 0
        self._start_process()

    def _start_process(self) -> None:
        self._workspace = tempfile.TemporaryDirectory(prefix=f"rox-godot-{self.port}-")
        project = Path(self._workspace.name) / "project"
        shutil.copytree(
            self.source_project,
            project,
            ignore=shutil.ignore_patterns(".godot", "*.tmp", "*.log"),
        )
        command = [self.godot_binary, "--path", str(project), "--headless"]
        if self.render_mode is None:
            command.append("--disable-render-loop")
        command.extend(["--", f"--port={self.port}"])
        self._process = subprocess.Popen(
            command,
            cwd=project,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.STDOUT,
            text=True,
        )
        deadline = time.monotonic() + self.startup_timeout_s
        last_error: OSError | None = None
        while time.monotonic() < deadline:
            if self._process.poll() is not None:
                raise RuntimeError(f"Godot training process exited with code {self._process.returncode}.")
            try:
                self._request("state")
                return
            except OSError as exc:
                last_error = exc
                time.sleep(0.1)
        self.close()
        raise TimeoutError(f"Godot training bridge did not become ready: {last_error}")

    def _request(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        self._request_id += 1
        request = {
            "version": 2,
            "id": self._request_id,
            "method": method,
            "params": params or {},
        }
        with socket.create_connection(("127.0.0.1", self.port), timeout=3.0) as connection:
            connection.sendall((json.dumps(request, allow_nan=False) + "\n").encode("utf-8"))
            stream = connection.makefile("rb")
            raw = stream.readline(1024 * 1024)
        if not raw:
            raise ConnectionError("Godot training bridge closed without a response.")
        response = json.loads(raw.decode("utf-8"))
        if response.get("version") != 2 or response.get("id") != self._request_id:
            raise ConnectionError("Godot training bridge protocol mismatch.")
        if not response.get("ok"):
            raise RuntimeError(response.get("error") or "Godot training request failed.")
        return response.get("payload", {})

    @staticmethod
    def _observation(payload: dict[str, Any]) -> np.ndarray:
        values = payload.get("observation")
        if not isinstance(values, list) or len(values) != 30:
            raise ValueError("Godot returned an invalid reach-task observation.")
        observation = np.asarray(values, dtype=np.float32)
        if not np.all(np.isfinite(observation)):
            raise ValueError("Godot returned non-finite observations.")
        return np.clip(observation, -1.0, 1.0)

    def reset(self, *, seed: int | None = None, options: dict[str, Any] | None = None):
        super().reset(seed=seed)
        if self._recorder is not None and self._recorder.episode_id is not None:
            self._recorder.finish(outcome="aborted")
        reset_options = dict(options or {})
        if seed is not None:
            reset_options["seed"] = int(seed)
        payload = self._request("reset", reset_options)
        observation = self._observation(payload)
        self._last_observation = observation.copy()
        if self.dataset_root is not None:
            from rox.robotics.episodes import EpisodeRecorder
            if self._recorder is None:
                self._recorder = EpisodeRecorder(self.dataset_root)
            self._recorder.start(
                task="reach randomized target",
                robot_id="rox-godot-training",
                scene="Training/rox_training.tscn",
                features={"observation": 30, "action": 18, "action_type": "continuous", "arms": 3, "base_axes": 3, "turret_yaw": 1},
            )
        return observation, {"distance_m": float(payload.get("distance", 0.0))}

    def step(self, action: np.ndarray):
        values = np.asarray(action, dtype=np.float32)
        if values.shape != (18,) or not np.all(np.isfinite(values)):
            raise ValueError("ROX action must contain 18 finite values.")
        values = np.clip(values, -1.0, 1.0)
        previous_observation = self._last_observation.copy() if self._last_observation is not None else None
        self._request("robot.command", {"params": {"actions": values.tolist()}})
        payload = self._request("step")
        observation = self._observation(payload)
        reward = float(payload.get("reward", 0.0))
        terminated = bool(payload.get("terminated", False))
        truncated = bool(payload.get("truncated", False))
        info = {
            "distance_m": float(payload.get("distance", 0.0)),
            "steps": int(payload.get("steps", 0)),
            "episode_reward": float(payload.get("episode_reward", 0.0)),
        }
        if self._recorder is not None and self._recorder.episode_id is not None:
            self._recorder.record(
                observation={"vector": previous_observation.tolist() if previous_observation is not None else []},
                action={"joint_velocity": values.tolist()},
                success=terminated,
            )
            if terminated or truncated:
                self._recorder.finish(outcome="success" if terminated else "unknown")
        self._last_observation = observation.copy()
        return observation, reward, terminated, truncated, info

    def render(self):
        return None

    def close(self) -> None:
        if self._recorder is not None and self._recorder.episode_id is not None:
            self._recorder.finish(outcome="aborted")
        process, self._process = self._process, None
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
        if self._workspace is not None:
            self._workspace.cleanup()
            self._workspace = None

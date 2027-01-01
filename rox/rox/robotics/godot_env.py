from __future__ import annotations

import base64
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

from rox.robotics.contracts import JointLimit, RobotCommand
from rox.robotics.controller import RobotController
from rox.robotics.runtime import RobotRuntime
from rox.robotics.safety import SafetySupervisor
from rox.robotics.sensors import LaserScan
from rox.robotics.navigation import AStarNavigationController, NavigationCommand, OccupancyGrid, Pose2D


class _GodotCommandSink:
    JOINT_NAMES = (
        "turret_yaw",
        "left_base_yaw", "left_shoulder_pitch", "left_elbow_pitch", "left_wrist_pitch", "left_wrist_roll",
        "right_base_yaw", "right_shoulder_pitch", "right_elbow_pitch", "right_wrist_pitch", "right_wrist_roll",
        "floor_base_yaw", "floor_shoulder_pitch", "floor_elbow_pitch", "floor_wrist_pitch",
    )

    def __init__(self, request) -> None:
        self._request = request

    def send(self, command: RobotCommand) -> dict[str, Any]:
        values = [
            command.base.get("forward", 0.0),
            command.base.get("lateral", 0.0),
            command.base.get("yaw", 0.0),
        ]
        values.extend(command.joints.get(name, 0.0) for name in self.JOINT_NAMES)
        return self._request("robot.command", {"params": {"actions": values}})

    def stop(self) -> None:
        self._request("robot.command", {"params": {"actions": [0.0] * 18}})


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
        default_reset_options: dict[str, Any] | None = None,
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
        self.default_reset_options = dict(default_reset_options or {})
        self._recorder = None
        self._last_observation: np.ndarray | None = None
        self.action_space = spaces.Box(low=-1.0, high=1.0, shape=(18,), dtype=np.float32)
        self.observation_space = spaces.Box(low=-1.0, high=1.0, shape=(30,), dtype=np.float32)
        self._workspace: tempfile.TemporaryDirectory[str] | None = None
        self._process: subprocess.Popen[str] | None = None
        self._log_path: Path | None = None
        self._log_stream = None
        self._request_id = 0
        self._connection: socket.socket | None = None
        self._reader = None
        self._start_process()
        limits = {name: JointLimit(-1.0, 1.0) for name in _GodotCommandSink.JOINT_NAMES}
        safety = SafetySupervisor(limits, max_base_component=1.0, max_yaw_component=1.0)
        self.controller = RobotController(_GodotCommandSink(self._request), safety)
        self.runtime = RobotRuntime(self.controller)
        self.runtime.arm(operator_confirmed=True)
        self._lease = self.runtime.acquire_control("ppo-training", ttl_s=2.0)

    def _start_process(self) -> None:
        self._workspace = tempfile.TemporaryDirectory(prefix=f"rox-godot-{self.port}-")
        project = Path(self._workspace.name) / "project"
        shutil.copytree(
            self.source_project,
            project,
            ignore=shutil.ignore_patterns(".godot", "*.tmp", "*.log"),
        )
        command = [self.godot_binary, "--path", str(project)]
        if self.render_mode is None:
            command.extend(["--headless", "--disable-render-loop"])
        command.extend(["--", f"--port={self.port}"])
        self._log_path = Path(self._workspace.name) / "godot.log"
        self._log_stream = self._log_path.open("w", encoding="utf-8")
        self._process = subprocess.Popen(
            command,
            cwd=project,
            stdout=self._log_stream,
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
        log_text = ""
        if self._log_path is not None and self._log_path.is_file():
            log_text = self._log_path.read_text(encoding="utf-8", errors="replace")[-6000:]
        self.close()
        raise TimeoutError(f"Godot training bridge did not become ready: {last_error}. Godot output:\n{log_text}")

    def _request(self, method: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        self._request_id += 1
        request = {
            "version": 2,
            "id": self._request_id,
            "method": method,
            "params": params or {},
        }
        # Keep one TCP connection per worker. Opening a fresh socket for every
        # simulation step can exhaust Windows ephemeral ports (WinError 10048)
        # because rapid close/reconnect cycles leave many ports in TIME_WAIT.
        try:
            if self._connection is None:
                self._connection = socket.create_connection(
                    ("127.0.0.1", self.port), timeout=3.0
                )
                self._connection.settimeout(3.0)
                self._reader = self._connection.makefile("rb")
            self._connection.sendall(
                (json.dumps(request, allow_nan=False) + "\n").encode("utf-8")
            )
            raw = self._reader.readline(1024 * 1024)
        except (OSError, TimeoutError):
            self._drop_connection()
            raise
        if not raw:
            self._drop_connection()
            raise ConnectionError("Godot training bridge closed without a response.")
        try:
            response = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            self._drop_connection()
            raise ConnectionError("Godot training bridge returned invalid JSON.") from exc
        if response.get("version") != 2 or response.get("id") != self._request_id:
            self._drop_connection()
            raise ConnectionError("Godot training bridge protocol mismatch.")
        if not response.get("ok"):
            raise RuntimeError(response.get("error") or "Godot training request failed.")
        payload = response.get("payload", {})
        if not isinstance(payload, dict):
            self._drop_connection()
            raise ConnectionError("Godot training bridge returned an invalid payload.")
        return payload

    def _drop_connection(self) -> None:
        reader, self._reader = self._reader, None
        connection, self._connection = self._connection, None
        if reader is not None:
            try:
                reader.close()
            except OSError:
                pass
        if connection is not None:
            try:
                connection.close()
            except OSError:
                pass

    def capture_frame(self) -> bytes:
        """Return the current Godot viewport as PNG bytes."""
        payload = self._request("capture")
        encoded = payload.get("png_base64")
        if not isinstance(encoded, str) or not encoded:
            raise RuntimeError("Godot bridge returned no viewport image.")
        try:
            frame = base64.b64decode(encoded, validate=True)
        except ValueError as exc:
            raise RuntimeError("Godot bridge returned invalid image data.") from exc
        # Validate the PNG signature and IHDR before handing bytes to Pillow/YOLO.
        # This catches empty, truncated, or non-image bridge responses at the boundary.
        if len(frame) < 24 or frame[:8] != b"\x89PNG\r\n\x1a\n" or frame[12:16] != b"IHDR":
            raise RuntimeError("Godot bridge capture is not a valid PNG image.")
        width = int.from_bytes(frame[16:20], "big")
        height = int.from_bytes(frame[20:24], "big")
        if not 0 < width <= 8192 or not 0 < height <= 8192:
            raise RuntimeError(f"Godot bridge returned invalid camera dimensions: {width}x{height}.")
        return frame

    def gripper_command(self, operation: str, arm: int | None = None) -> dict[str, Any]:
        """Open or close one simulator gripper; Godot requires a tool-tip physics overlap to close."""
        normalized = operation.strip().lower()
        if normalized not in {"open", "close"}:
            raise ValueError("Gripper operation must be 'open' or 'close'.")
        params: dict[str, Any] = {"operation": normalized}
        if arm is not None:
            if isinstance(arm, bool) or not isinstance(arm, int) or arm not in range(3):
                raise ValueError("Arm must be 0, 1, or 2.")
            params["arm"] = arm
        payload = self._request("gripper.command", params)
        if payload.get("success") is not True or payload.get("verified") is not True:
            raise RuntimeError("Godot did not verify the gripper operation.")
        return payload

    def capture_spatial_probe(self) -> dict[str, Any]:
        """Return simulation-only ground-truth depth for the known training target."""
        payload = self._request("spatial_probe")
        if not isinstance(payload, dict) or not isinstance(payload.get("available"), bool):
            raise RuntimeError("Godot bridge returned an invalid spatial probe.")
        if payload["available"]:
            required = ("pixel_center", "depth_m", "camera_position_m", "intrinsics", "image_size")
            if any(key not in payload for key in required):
                raise RuntimeError("Godot spatial probe is missing calibrated measurements.")
        return payload

    def plan_navigation_step(
        self,
        grid: OccupancyGrid,
        controller: AStarNavigationController,
        goal_world_m: tuple[float, float],
    ) -> NavigationCommand | None:
        """Fuse a fresh simulator LiDAR scan and produce the next bounded A-star command.

        This method plans only; it does not bypass RobotController or directly
        write motor commands. The returned world-axis action must pass through
        the application's validated command path before execution.
        """
        if not isinstance(controller, AStarNavigationController):
            raise TypeError("controller must be an AStarNavigationController.")
        observation = self.update_navigation_map(grid)
        return controller.update(grid, observation["pose"], goal_world_m)

    def navigate_to(
        self,
        goal_world_m: tuple[float, float],
        *,
        grid: OccupancyGrid | None = None,
        controller: AStarNavigationController | None = None,
        max_steps: int = 200,
        cancel_event: Any | None = None,
        scan_timeout_s: float = 0.5,
    ) -> dict[str, Any]:
        """Execute a bounded, simulation-only LiDAR/A* navigation mission.

        Each control step is replanned from a new physics-frame LiDAR scan and
        passes through the existing Gym/runtime safety command path. Pose still
        comes from Godot simulator ground truth; this is not a physical-robot
        driver or a SLAM implementation.
        """
        if isinstance(max_steps, bool) or not isinstance(max_steps, int) or not 1 <= max_steps <= 250:
            raise ValueError("max_steps must be an integer between 1 and 250.")
        if not np.isfinite(scan_timeout_s) or scan_timeout_s <= 0:
            raise ValueError("scan_timeout_s must be finite and positive.")
        if not isinstance(goal_world_m, (tuple, list)) or len(goal_world_m) != 2:
            raise ValueError("goal_world_m must contain exactly two coordinates.")
        if not all(np.isfinite(float(value)) for value in goal_world_m):
            raise ValueError("Navigation goal coordinates must be finite.")
        grid = grid or OccupancyGrid(300, 300, resolution_m=0.1, origin_x_m=-15.0, origin_z_m=-15.0)
        controller = controller or AStarNavigationController(robot_radius_m=0.35)
        if not isinstance(grid, OccupancyGrid) or not isinstance(controller, AStarNavigationController):
            raise TypeError("Navigation requires an OccupancyGrid and AStarNavigationController.")
        goal = (float(goal_world_m[0]), float(goal_world_m[1]))
        if grid.world_to_cell(*goal) is None:
            return {"status": "goal_outside_map", "steps": 0}

        zero_action = np.zeros(18, dtype=np.float32)
        previous_sequence: int | None = None
        consecutive_collisions = 0
        for step_index in range(max_steps):
            if cancel_event is not None and cancel_event.is_set():
                self.step(zero_action)
                return {"status": "cancelled", "steps": step_index}

            if previous_sequence is not None:
                deadline = time.monotonic() + scan_timeout_s
                while True:
                    scan = self.read_scan()
                    if scan.sequence > previous_sequence:
                        break
                    if time.monotonic() >= deadline:
                        self.step(zero_action)
                        return {"status": "sensor_stale", "steps": step_index}
                    time.sleep(0.02)

            command = self.plan_navigation_step(grid, controller, goal)
            current_scan = self.read_scan()
            previous_sequence = current_scan.sequence
            if command is None:
                self.step(zero_action)
                return {"status": "no_safe_path", "steps": step_index}
            if command.reached_goal:
                self.step(zero_action)
                return {
                    "status": "reached_goal",
                    "steps": step_index,
                    "path_world_m": command.path_world_m,
                    "waypoint_world_m": command.waypoint_world_m,
                }

            action = zero_action.copy()
            action[0] = command.action_x
            action[1] = command.action_z
            _, _, terminated, truncated, info = self.step(action)
            if info.get("base_collision_blocked", False):
                consecutive_collisions += 1
                if consecutive_collisions >= 3:
                    self.step(zero_action)
                    return {"status": "blocked_by_collision", "steps": step_index + 1}
            else:
                consecutive_collisions = 0
            if terminated or truncated:
                return {
                    "status": "training_episode_ended",
                    "steps": step_index + 1,
                    "terminated": bool(terminated),
                    "truncated": bool(truncated),
                }

        self.step(zero_action)
        return {"status": "step_limit", "steps": max_steps}

    def update_navigation_map(self, grid: OccupancyGrid) -> dict[str, Any]:
        """Fuse a live LiDAR scan with simulator pose into an occupancy grid.

        The pose is explicitly simulator ground truth; this is not SLAM or
        hardware localization. The occupancy updates themselves use LiDAR rays.
        """
        if not isinstance(grid, OccupancyGrid):
            raise TypeError("grid must be an OccupancyGrid.")
        state = self._request("state")
        position = state.get("base_position")
        yaw = state.get("base_yaw")
        if not isinstance(position, list) or len(position) != 3:
            raise RuntimeError("Godot state is missing the robot base position.")
        if any(isinstance(value, bool) or not isinstance(value, (int, float)) for value in position):
            raise RuntimeError("Godot base position contains invalid coordinates.")
        if isinstance(yaw, bool) or not isinstance(yaw, (int, float)):
            raise RuntimeError("Godot state is missing a valid base yaw.")
        pose = Pose2D(float(position[0]), float(position[2]), float(yaw))
        scan = self.read_scan()
        occupied = grid.update_scan(scan, pose)
        return {
            "pose_source": "godot_simulator_ground_truth",
            "sensor_source": "godot_physics_raycasts",
            "occupied_endpoints_updated": occupied,
            "pose": pose,
            "scan": scan,
        }

    def read_scan(self) -> LaserScan:
        """Implement the transport-neutral LidarSource contract."""
        return self.lidar_scan()

    def lidar_scan(self) -> LaserScan:
        """Capture a real physics-raycast scan from the running Godot simulation."""
        payload: dict[str, Any] | None = None
        for _ in range(10):
            try:
                payload = self._request("lidar.scan")
                break
            except RuntimeError as exc:
                if "No physics-frame LiDAR sample is available yet." not in str(exc):
                    raise
                time.sleep(0.02)
        if payload is None:
            raise TimeoutError("Godot did not publish a physics-frame LiDAR sample.")
        if payload.get("source") != "godot_physics_raycasts":
            raise RuntimeError("Godot did not identify the LiDAR source as physics raycasts.")
        ranges = payload.get("ranges_m")
        if not isinstance(ranges, list):
            raise RuntimeError("Godot LiDAR response is missing range samples.")
        scan = LaserScan.create(
            ranges,
            angle_min_rad=float(payload.get("angle_min_rad", float("nan"))),
            angle_increment_rad=float(payload.get("angle_increment_rad", float("nan"))),
            range_min_m=float(payload.get("range_min_m", float("nan"))),
            range_max_m=float(payload.get("range_max_m", float("nan"))),
            sequence=payload.get("sequence", 0),
        )
        ray_count = payload.get("ray_count")
        hit_count = payload.get("hit_count")
        if isinstance(ray_count, bool) or not isinstance(ray_count, int) or ray_count != len(scan.ranges_m):
            raise RuntimeError("Godot LiDAR ray count does not match its sample array.")
        if isinstance(hit_count, bool) or not isinstance(hit_count, int) or not 0 <= hit_count <= ray_count:
            raise RuntimeError("Godot LiDAR hit count is outside the scan bounds.")
        if any(value > scan.range_max_m for value in scan.ranges_m):
            raise RuntimeError("Godot LiDAR returned a distance beyond its configured maximum.")
        return scan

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
        reset_options = dict(self.default_reset_options)
        reset_options.update(options or {})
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
        return observation, {
            "distance_m": float(payload.get("distance", 0.0)),
            "environment_profile": str(payload.get("environment_profile", "unknown")),
            "environment_seed": int(payload.get("environment_seed", seed if seed is not None else -1)),
            "obstacle_count": int(payload.get("obstacle_count", 0)),
        }

    def step(self, action: np.ndarray):
        values = np.asarray(action, dtype=np.float32)
        if values.shape != (18,) or not np.all(np.isfinite(values)):
            raise ValueError("ROX action must contain 18 finite values.")
        values = np.clip(values, -1.0, 1.0)
        previous_observation = self._last_observation.copy() if self._last_observation is not None else None
        # Worker startup and PPO setup can outlast the short safety lease.
        # Reacquire only after expiry; never dispatch with a stale token.
        try:
            self._lease = self.runtime.refresh_control(self._lease.token, ttl_s=2.0)
        except PermissionError:
            self._lease = self.runtime.acquire_control("ppo-training", ttl_s=2.0)
        joint_values = dict(zip(_GodotCommandSink.JOINT_NAMES, values[3:].tolist(), strict=True))
        command = RobotCommand(
            joints=joint_values,
            base={"forward": float(values[0]), "lateral": float(values[1]), "yaw": float(values[2])},
            deadman=True,
            source="policy",
        )
        self.runtime.command(self._lease.token, command)
        payload = self._request("step")
        observation = self._observation(payload)
        reward = float(payload.get("reward", 0.0))
        terminated = bool(payload.get("terminated", False))
        truncated = bool(payload.get("truncated", False))
        info = {
            "distance_m": float(payload.get("distance", 0.0)),
            "steps": int(payload.get("steps", 0)),
            "episode_reward": float(payload.get("episode_reward", 0.0)),
            "base_collision_blocked": bool(payload.get("base_collision_blocked", False)),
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
        self._drop_connection()
        if self._recorder is not None and self._recorder.episode_id is not None:
            self._recorder.finish(outcome="aborted")
        if hasattr(self, "runtime"):
            try:
                self.runtime.release_control(self._lease.token)
            except (OSError, RuntimeError):
                pass
        process, self._process = self._process, None
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
        if self._log_stream is not None:
            self._log_stream.close()
            self._log_stream = None
        if self._workspace is not None:
            self._workspace.cleanup()
            self._workspace = None

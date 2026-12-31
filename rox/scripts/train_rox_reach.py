from __future__ import annotations

import argparse
import socket
import time
from pathlib import Path

from stable_baselines3 import PPO
from stable_baselines3.common.callbacks import BaseCallback, CheckpointCallback
from stable_baselines3.common.monitor import Monitor
from stable_baselines3.common.vec_env import DummyVecEnv, SubprocVecEnv

from rox.robotics.godot_env import GodotReachEnv



class WallClockLimitCallback(BaseCallback):
    """Stop training cleanly after a wall-clock budget."""

    def __init__(self, hours: float) -> None:
        super().__init__(verbose=1)
        self.duration_s = hours * 3600.0
        self.started_at = 0.0

    def _on_training_start(self) -> None:
        self.started_at = time.monotonic()

    def _on_step(self) -> bool:
        elapsed = time.monotonic() - self.started_at
        if elapsed >= self.duration_s:
            print(f"Wall-clock training budget reached ({elapsed:.1f}s). Saving final model.")
            return False
        return True


def allocate_ports(count: int, preferred: int) -> list[int]:
    """Choose distinct free localhost ports, avoiding stale Godot workers."""
    chosen: list[int] = []
    reservations: list[socket.socket] = []
    try:
        for offset in range(count):
            candidate = preferred + offset
            probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            try:
                probe.bind(("127.0.0.1", candidate))
            except OSError:
                probe.close()
                probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                probe.bind(("127.0.0.1", 0))
                candidate = int(probe.getsockname()[1])
            if candidate in chosen:
                probe.close()
                raise RuntimeError("Could not allocate distinct ROX worker ports.")
            chosen.append(candidate)
            reservations.append(probe)
        return chosen
    finally:
        for probe in reservations:
            probe.close()


def make_environment(project: Path, godot: str, port: int):
    def create():
        return Monitor(GodotReachEnv(project, godot_binary=godot, port=port))
    return create


def main() -> None:
    parser = argparse.ArgumentParser(description="Train ROX's Godot reach-task policy with PPO.")
    parser.add_argument("--godot", default="godot", help="Godot 4.6 executable path.")
    parser.add_argument("--steps", type=int, default=200_000, help="Maximum steps; with --hours, also acts as a safety ceiling.")
    parser.add_argument("--hours", type=float, default=None, help="Stop cleanly after this wall-clock duration.")
    parser.add_argument("--envs", type=int, default=2, help="Parallel independent Godot training instances.")
    parser.add_argument("--port", type=int, default=5127, help="First localhost bridge port.")
    parser.add_argument("--output", type=Path, default=Path(".rox/models/rox_reach_ppo"))
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args()
    if args.steps <= 0 or args.envs <= 0:
        parser.error("--steps and --envs must be positive.")
    if args.hours is not None and args.hours <= 0:
        parser.error("--hours must be positive.")
    if args.port < 1024 or args.port + args.envs - 1 > 65535:
        parser.error("The requested bridge port range is invalid.")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    project = Path(__file__).resolve().parents[1] / "Training"
    ports = allocate_ports(args.envs, args.port)
    print(f"ROX worker bridge ports: {', '.join(map(str, ports))}", flush=True)
    factories = [make_environment(project, args.godot, port) for port in ports]
    env = DummyVecEnv(factories) if args.envs == 1 else SubprocVecEnv(factories, start_method="spawn")
    checkpoint = CheckpointCallback(
        save_freq=max(args.envs, (max(10_000, min(50_000, args.steps // 4)) // args.envs)),
        save_path=str(args.output.parent / "checkpoints"),
        name_prefix="rox_reach",
    )
    model = PPO(
        "MlpPolicy",
        env,
        learning_rate=3e-4,
        n_steps=1024,
        batch_size=64,
        gamma=0.99,
        gae_lambda=0.95,
        clip_range=0.2,
        verbose=1,
        seed=args.seed,
        tensorboard_log=str(args.output.parent / "tensorboard"),
    )
    try:
        callbacks = [checkpoint]
        if args.hours is not None:
            callbacks.append(WallClockLimitCallback(args.hours))
        model.learn(total_timesteps=args.steps, callback=callbacks, progress_bar=False)
        model.save(str(args.output))
    finally:
        try:
            env.close()
        except (EOFError, BrokenPipeError, OSError) as exc:
            # A worker may already have exited; preserve the original training error.
            print(f"Environment shutdown warning: {exc}")


if __name__ == "__main__":
    main()

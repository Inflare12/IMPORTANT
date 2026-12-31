from __future__ import annotations

"""Parallel visual PPO training with one independent Godot process per worker."""

import argparse
import multiprocessing as mp
import socket
import time
from functools import partial
from pathlib import Path

from rox.robotics.godot_env import GodotReachEnv
from rox.robotics.multimodal_backends import UltralyticsVisionBackend
from rox.robotics.vision_policy import VisionReachEnv


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _build_worker(project: str, godot: str, weights: str, seed: int, port: int, profile_index: int):
    """Build inside the child process; never share a Godot process between workers."""
    detector = UltralyticsVisionBackend(Path(weights))
    raw_env = GodotReachEnv(
        Path(project),
        godot_binary=godot,
        port=port,
        render_mode="human",
        default_reset_options={"profile_index": profile_index},
    )
    return VisionReachEnv(raw_env, detector)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--godot", required=True, help="Godot GUI executable.")
    parser.add_argument("--vision-model", type=Path, required=True, help="Trained local YOLO best.pt.")
    parser.add_argument("--minutes", type=float, default=20.0)
    parser.add_argument("--n-envs", type=int, default=2)
    parser.add_argument("--output", type=Path, default=Path(".rox/models/rox_parallel_visual_ppo.zip"))
    parser.add_argument("--seed", type=int, default=2026)
    args = parser.parse_args()
    weights = args.vision_model.expanduser().resolve()
    godot = str(Path(args.godot).expanduser().resolve())
    project = str(Path(__file__).resolve().parents[1] / "Training")
    if not weights.is_file():
        parser.error(f"Vision weights not found: {weights}")
    if not Path(godot).is_file():
        parser.error(f"Godot executable not found: {godot}")
    if not 1 <= args.n_envs <= 4:
        parser.error("--n-envs must be between 1 and 4 (each worker launches a Godot GUI).")
    if not 0.1 <= args.minutes <= 240:
        parser.error("--minutes must be between 0.1 and 240.")

    try:
        from stable_baselines3 import PPO
        from stable_baselines3.common.callbacks import BaseCallback
        from stable_baselines3.common.vec_env import SubprocVecEnv, VecMonitor
    except ImportError as exc:
        raise SystemExit("Install ROX RL dependencies: pip install -e '.[training,rl,vision]'") from exc

    class TimeBudget(BaseCallback):
        def __init__(self, seconds: float):
            super().__init__()
            self.deadline = time.monotonic() + seconds

        def _on_step(self) -> bool:
            return time.monotonic() < self.deadline

    ports = [_free_port() for _ in range(args.n_envs)]
    env_fns = [
        partial(_build_worker, project, godot, str(weights), args.seed + i * 1009, ports[i], (i + 2) % 13)
        for i in range(args.n_envs)
    ]
    # Spawn is required on Windows. Each worker owns a separate Godot scene,
    # bridge port, target, obstacle layout and episode stream. Each worker is
    # pinned to one profile across resets, so it does not teleport between areas.
    env = VecMonitor(SubprocVecEnv(env_fns, start_method="spawn"))
    env.seed(args.seed)
    try:
        model = PPO(
            "MlpPolicy",
            env,
            verbose=1,
            seed=args.seed,
            n_steps=128,
            batch_size=64,
            learning_rate=3e-4,
            device="auto",
        )
        model.learn(total_timesteps=10_000_000, callback=TimeBudget(args.minutes * 60.0))
        output = args.output.expanduser().resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        model.save(str(output))
        print(f"[DONE] Parallel visual PPO saved: {output}")
        print(f"[VERIFY] Independent Godot workers: {args.n_envs}; ports: {ports}")
        print("[NOTE] Each worker runs its own seeded environment. PPO updates one shared policy from all workers.")
    finally:
        env.close()


if __name__ == "__main__":
    mp.freeze_support()
    main()

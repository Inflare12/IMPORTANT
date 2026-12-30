from __future__ import annotations

import argparse
from pathlib import Path

from stable_baselines3 import PPO
from stable_baselines3.common.callbacks import CheckpointCallback
from stable_baselines3.common.monitor import Monitor

from rox.robotics.godot_env import GodotReachEnv


def main() -> None:
    parser = argparse.ArgumentParser(description="Train ROX's Godot reach-task policy with PPO.")
    parser.add_argument("--godot", default="godot", help="Godot 4.6 executable path.")
    parser.add_argument("--steps", type=int, default=200_000)
    parser.add_argument("--port", type=int, default=5127)
    parser.add_argument("--output", type=Path, default=Path(".rox/models/rox_reach_ppo"))
    parser.add_argument("--seed", type=int, default=7)
    args = parser.parse_args()
    if args.steps <= 0:
        parser.error("--steps must be positive.")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    env = Monitor(GodotReachEnv(Path(__file__).resolve().parents[1] / "Training", godot_binary=args.godot, port=args.port))
    checkpoint = CheckpointCallback(
        save_freq=max(10_000, min(50_000, args.steps // 4)),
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
        model.learn(total_timesteps=args.steps, callback=checkpoint, progress_bar=False)
        model.save(str(args.output))
    finally:
        env.close()


if __name__ == "__main__":
    main()

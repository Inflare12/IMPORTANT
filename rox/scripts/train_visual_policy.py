from __future__ import annotations

"""Train PPO using YOLO camera detections as its ONLY policy observation."""
import argparse
import time
from pathlib import Path

from rox.robotics.godot_env import GodotReachEnv
from rox.robotics.multimodal_backends import UltralyticsVisionBackend
from rox.robotics.vision_policy import VisionReachEnv


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--godot", required=True, help="Godot GUI executable.")
    parser.add_argument("--vision-model", type=Path, required=True, help="Trained local YOLO best.pt.")
    parser.add_argument("--minutes", type=float, default=10.0)
    parser.add_argument("--output", type=Path, default=Path(".rox/models/rox_visual_ppo.zip"))
    parser.add_argument("--seed", type=int, default=2026)
    args = parser.parse_args()
    weights = args.vision_model.expanduser().resolve()
    if not weights.is_file():
        parser.error(f"Vision weights not found: {weights}")
    if not 0.1 <= args.minutes <= 120:
        parser.error("--minutes must be between 0.1 and 120.")

    try:
        from stable_baselines3 import PPO
        from stable_baselines3.common.callbacks import BaseCallback
    except ImportError as exc:
        raise SystemExit("Install ROX RL dependencies: pip install -e '.[training,rl,vision]'") from exc

    class TimeBudget(BaseCallback):
        def __init__(self, seconds: float):
            super().__init__()
            self.deadline = time.monotonic() + seconds

        def _on_step(self) -> bool:
            return time.monotonic() < self.deadline

    detector = UltralyticsVisionBackend(weights)
    env = VisionReachEnv(
        GodotReachEnv(
            Path(__file__).resolve().parents[1] / "Training",
            godot_binary=str(Path(args.godot).expanduser().resolve()),
            port=free_port(),
            render_mode="human",
        ),
        detector,
    )
    try:
        model = PPO(
            "MlpPolicy",
            env,
            verbose=1,
            seed=args.seed,
            n_steps=256,
            batch_size=64,
            learning_rate=3e-4,
            device="auto",
        )
        model.learn(total_timesteps=10_000_000, callback=TimeBudget(args.minutes * 60.0))
        output = args.output.expanduser().resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        model.save(str(output))
        print(f"[DONE] Visual PPO policy saved: {output}")
        print("[VERIFY] Policy observation is 6 YOLO-derived camera features; reward is privileged simulator feedback.")
    finally:
        env.close()


def free_port() -> int:
    import socket
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


if __name__ == "__main__":
    main()

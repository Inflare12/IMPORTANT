from __future__ import annotations

import argparse
import json
from pathlib import Path

from stable_baselines3 import PPO

from rox.robotics.godot_env import GodotReachEnv


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate a trained ROX three-arm reach policy.")
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--godot", default="godot")
    parser.add_argument("--episodes", type=int, default=30)
    parser.add_argument("--port", type=int, default=5127)
    args = parser.parse_args()
    if args.episodes <= 0:
        parser.error("--episodes must be positive.")
    if not args.model.is_file() and not args.model.with_suffix(".zip").is_file():
        parser.error(f"Model file not found: {args.model}")

    model = PPO.load(str(args.model))
    env = GodotReachEnv(Path(__file__).resolve().parents[1] / "Training", godot_binary=args.godot, port=args.port)
    results = []
    try:
        for episode in range(args.episodes):
            observation, reset_info = env.reset(seed=episode)
            total_reward = 0.0
            info = {}
            while True:
                action, _ = model.predict(observation, deterministic=True)
                observation, reward, terminated, truncated, info = env.step(action)
                total_reward += float(reward)
                if terminated or truncated:
                    results.append({
                        "episode": episode,
                        "environment_profile": reset_info.get("environment_profile", "unknown"),
                        "environment_seed": reset_info.get("environment_seed", episode),
                        "success": bool(terminated),
                        "steps": int(info.get("steps", 0)),
                        "final_distance_m": float(info.get("distance_m", 0.0)),
                        "reward": total_reward,
                    })
                    break
    finally:
        env.close()

    successes = sum(1 for result in results if result["success"])
    by_environment: dict[str, list[dict]] = {}
    for result in results:
        by_environment.setdefault(result["environment_profile"], []).append(result)
    environment_summary = {}
    for profile, profile_results in sorted(by_environment.items()):
        profile_successes = sum(1 for result in profile_results if result["success"])
        environment_summary[profile] = {
            "episodes": len(profile_results),
            "successes": profile_successes,
            "success_rate": profile_successes / len(profile_results),
            "mean_steps": sum(result["steps"] for result in profile_results) / len(profile_results),
            "mean_final_distance_m": sum(result["final_distance_m"] for result in profile_results) / len(profile_results),
        }
    print(json.dumps({
        "episodes": len(results),
        "successes": successes,
        "success_rate": successes / len(results),
        "mean_steps": sum(result["steps"] for result in results) / len(results),
        "mean_final_distance_m": sum(result["final_distance_m"] for result in results) / len(results),
        "by_environment": environment_summary,
        "results": results,
    }, indent=2))


if __name__ == "__main__":
    main()

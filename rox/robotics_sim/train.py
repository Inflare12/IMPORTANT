"""Train or evaluate the main ROX physics scene with upstream Godot RL Agents."""
from __future__ import annotations

import argparse
import csv
import json
import os
from pathlib import Path
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "external" / "godot_rl_agents"))

import numpy as np
from godot_rl.core.godot_env import GodotEnv
from godot_rl.wrappers.stable_baselines_wrapper import StableBaselinesGodotEnv
from stable_baselines3 import PPO
from stable_baselines3.common.callbacks import BaseCallback, CheckpointCallback
from stable_baselines3.common.vec_env import VecMonitor

try:
    from .evaluation import held_out_seeds
    from .training_readiness import audit_training_sources
except ImportError:  # Support direct execution: python rox/robotics_sim/train.py
    from evaluation import held_out_seeds
    from training_readiness import audit_training_sources


class RoxVecEnv(StableBaselinesGodotEnv):
    def __init__(self, godot: str, count: int, seed: int, task: str, port: int,
                 focused: bool = False, shaped: bool = False):
        self.processes = []
        self.envs = []
        self.n_parallel = count
        self.results = None
        try:
            for i in range(count):
                command = [godot, "--path", str(ROOT / "rox"),
                           "res://robotics_sim/training.tscn",
                           f"--port={port+i}", f"--env_seed={seed+i}", f"--task={task}"]
                if focused:
                    command.append("--focused")
                if shaped:
                    command.append("--shaped")
                proc = subprocess.Popen(command, stdout=subprocess.DEVNULL)
                self.processes.append(proc)
                # The upstream client listens for the Godot process to connect.
                self.envs.append(GodotEnv(env_path=None, port=port+i, convert_action_space=True))
                actual_task = self.envs[-1].call("get_task")[0]
                if actual_task != task:
                    raise RuntimeError(f"Godot started task {actual_task!r}, expected {task!r}.")
                if bool(self.envs[-1].call("get_focused")[0]) != focused:
                    raise RuntimeError("Godot started with the wrong control mode.")
                if bool(self.envs[-1].call("get_shaped")[0]) != shaped:
                    raise RuntimeError("Godot started with the wrong reward mode.")
            self._check_valid_action_space()
        except BaseException:
            self.close()
            raise

    @staticmethod
    def _normalise_observation(observation):
        # Godot RL Agents may decode Box observations as float64 even when the
        # declared policy contract is float32. Keep the proprioception contract
        # identical for PPO training, smoke tests, and evaluation.
        if isinstance(observation, dict) and "obs" in observation:
            values = np.asarray(observation["obs"], dtype=np.float32)
            if not np.isfinite(values).all():
                raise RuntimeError("Godot returned non-finite proprioception values.")
            observation = dict(observation)
            observation["obs"] = values
        return observation

    def reset(self):
        return self._normalise_observation(super().reset())

    def step_wait(self):
        observation, rewards, dones, infos = super().step_wait()
        return self._normalise_observation(observation), rewards, dones, infos

    def seed(self, seed=None):
        # Godot seeds are set at process launch.
        return [seed + i if seed is not None else None for i in range(self.num_envs)]

    def close(self):
        for env in self.envs:
            try:
                env.close()
            except Exception:
                pass
        for proc in self.processes:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()


class Metrics(BaseCallback):
    def __init__(self, path: Path):
        super().__init__()
        self.path = path

    def _on_step(self) -> bool:
        for info, done in zip(self.locals.get("infos", []), self.locals.get("dones", [])):
            if done and "episode" in info:
                ep = info["episode"]
                with self.path.open("a", newline="", encoding="utf-8") as f:
                    csv.writer(f).writerow([self.num_timesteps, ep["r"], ep["l"]])
        return True

    def _on_rollout_end(self) -> None:
        values = {}
        for key, value in self.model.logger.name_to_value.items():
            if isinstance(value, (int, float, np.number)) and np.isfinite(value):
                values[key] = float(value)
        with self.path.with_name("rollouts.jsonl").open("a", encoding="utf-8") as f:
            f.write(json.dumps({"steps": self.num_timesteps, "metrics": values}) + "\n")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--godot", default=os.getenv("ROX_GODOT_BIN", "godot"))
    parser.add_argument("--task", choices=["reach", "grasp", "lift", "place", "coordinate", "align", "navigate", "mobile"], default="reach")
    parser.add_argument("--count", type=int, default=1)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--port", type=int, default=11008)
    parser.add_argument("--steps", type=int, default=2048)
    parser.add_argument("--output", type=Path, help="Training/evaluation output directory")
    parser.add_argument("--evaluate", type=Path)
    parser.add_argument("--resume", type=Path, help="Initialize training from a compatible PPO checkpoint")
    parser.add_argument("--episodes", type=int, default=5)
    parser.add_argument("--evaluation-seed", type=int, help="Held-out seed range start; must not overlap training seeds.")
    parser.add_argument("--focused", action="store_true", help="Restrict actions to joints used by this task")
    parser.add_argument("--shaped", action="store_true", help="Add height and pinch rewards for lift tasks")
    parser.add_argument("--diagnostic-privileged-training", action="store_true", help="Explicitly allow diagnostic-only training despite readiness blockers.")
    parser.add_argument("--camera-smoke", action="store_true", help="Launch one graphical Godot environment and verify all three camera tensors; does not train.")
    args = parser.parse_args()
    if args.count < 1 or args.steps < 1 or args.episodes < 1:
        parser.error("Counts and steps must be positive.")
    if args.camera_smoke:
        if args.count != 1:
            parser.error("Camera smoke test requires --count 1.")
        smoke_env = RoxVecEnv(args.godot, 1, args.seed, args.task, args.port)
        try:
            camera_obs = smoke_env.reset()
            expected_keys = {"top_vision2d", "middle_vision2d", "lower_vision2d"}
            if not expected_keys.issubset(camera_obs):
                parser.error("Godot did not return all three camera observation keys.")
            camera_report = {}
            for key in sorted(expected_keys):
                frame = np.asarray(camera_obs[key])
                if frame.shape != (1, 64, 64, 3) or frame.dtype != np.uint8:
                    parser.error(f"{key} has invalid shape or dtype: {frame.shape}, {frame.dtype}.")
                spread = float(np.std(frame))
                if not np.isfinite(spread) or spread < 1.0:
                    parser.error(f"{key} appears blank or unrendered (pixel standard deviation {spread:.3f}).")
                camera_report[key] = {
                    "shape": list(frame.shape[1:]),
                    "dtype": str(frame.dtype),
                    "pixel_std": spread,
                    "sha256": __import__("hashlib").sha256(frame.tobytes()).hexdigest(),
                }
            if len({camera_report[key]["sha256"] for key in sorted(expected_keys)}) != 3:
                parser.error("The three camera streams are identical; camera pose/update integration is not verified.")
            proprio = np.asarray(camera_obs.get("obs"))
            if proprio.shape != (1, 22) or proprio.dtype != np.float32 or not np.isfinite(proprio).all():
                parser.error(f"Invalid 22-value proprioception tensor: {proprio.shape}, {proprio.dtype}.")
            if smoke_env.action_space.shape != (20,):
                parser.error(f"Invalid continuous action space: {smoke_env.action_space}.")
            # Exercise the exact SB3 MultiInputPolicy/CNN path used by training.
            # SB3 may transpose channel-last uint8 images internally; use model.env
            # for the matching policy-side observation contract.
            smoke_model = PPO(
                "MultiInputPolicy", smoke_env, n_steps=32, batch_size=32,
                device="cpu", verbose=0,
            )
            policy_obs = smoke_model.env.reset()
            policy_action, _ = smoke_model.predict(policy_obs, deterministic=False)
            policy_action = np.asarray(policy_action)
            if policy_action.shape != (1, 20) or not np.isfinite(policy_action).all():
                parser.error(f"SB3 policy produced an invalid action tensor: {policy_action.shape}.")
            next_obs, _, _, _ = smoke_model.env.step(policy_action)
            for key in expected_keys:
                expected_shape = smoke_model.observation_space.spaces[key].shape
                if np.asarray(next_obs[key]).shape != (1, *expected_shape):
                    parser.error(f"SB3 camera tensor changed shape after a real environment step: {key}.")
            camera_report["sb3_policy_forward_pass"] = {
                "status": "passed",
                "action_shape": list(policy_action.shape),
                "action_finite": True,
                "environment_step": "passed",
            }
        finally:
            smoke_env.close()
        marker_path = ROOT / "rox" / "robotics_sim" / "camera_training_smoke.json"
        marker_path.write_text(json.dumps({
            "status": "passed",
            "task": args.task,
            "seed": args.seed,
            "godot_executable": str(args.godot),
            "camera_observations": camera_report,
            "note": "Generated by --camera-smoke on this machine; rerun after renderer or camera changes.",
        }, indent=2), encoding="utf-8")
        print(f"Camera smoke test passed; evidence written to {marker_path}")
        return
    if args.output is None:
        parser.error("--output is required for training or evaluation.")
    readiness = audit_training_sources(ROOT)
    if not readiness.ready and not args.diagnostic_privileged_training:
        parser.error("ROX is not ready for genuine camera-grounded training:\n- " +
                     "\n- ".join(readiness.blockers) +
                     "\nUse --diagnostic-privileged-training only for explicitly labelled simulator debugging; it does not meet the ROX learning requirement.")
    if args.diagnostic_privileged_training and readiness.blockers:
        print("WARNING: DIAGNOSTIC PRIVILEGED TRAINING ONLY; NOT DEPLOYMENT-READY")
        for blocker in readiness.blockers:
            print("BLOCKER:", blocker)
    if args.focused and not args.diagnostic_privileged_training:
        parser.error("--focused restricts the learned action space by task and is diagnostic-only.")
    if args.task == "place" and not args.diagnostic_privileged_training:
        parser.error("Place training is blocked until the deployed policy has independently verified place success.")
    if args.evaluate and args.resume:
        parser.error("Choose either evaluation or resumed training.")
    if args.resume:
        config_path = args.resume.parent / "run_config.json"
        if not config_path.exists():
            parser.error("Resuming requires the checkpoint's run_config.json.")
        source = json.loads(config_path.read_text(encoding="utf-8"))
        if (source["task"] == "place") != (args.task == "place"):
            parser.error("Place has a different observation space and cannot be transferred.")
        if bool(source["focused"]) != args.focused:
            parser.error("Resume with the same control mode as the source checkpoint.")
    if args.evaluate:
        config_path = args.evaluate.parent / "run_config.json"
        if not config_path.exists():
            parser.error("Held-out evaluation requires the checkpoint's run_config.json.")
        config = json.loads(config_path.read_text(encoding="utf-8"))
        if config["task"] != args.task:
            parser.error("Checkpoint task does not match --task.")
        args.focused = bool(config["focused"])
        args.shaped = bool(config.get("shaped", False))
    evaluation_seed_values = None
    env_seed = args.seed
    if args.evaluate:
        source_config = json.loads((args.evaluate.parent / "run_config.json").read_text(encoding="utf-8"))
        evaluation_seed = (args.evaluation_seed if args.evaluation_seed is not None
                           else source_config["seed"] + source_config["environments"] + 1000)
        try:
            evaluation_seed_values = held_out_seeds(
                int(source_config["seed"]), int(source_config["environments"]),
                evaluation_seed, args.count
            )
        except ValueError as exc:
            parser.error(str(exc))
        env_seed = evaluation_seed
    elif args.evaluation_seed is not None:
        parser.error("--evaluation-seed is only valid with --evaluate.")
    args.output.mkdir(parents=True, exist_ok=False)
    (args.output / "run_config.json").write_text(json.dumps({"task": args.task,
        "focused": args.focused, "shaped": args.shaped, "seed": args.seed, "environments": args.count,
        "evaluation_seeds": evaluation_seed_values,
        "resumed_from": str(args.resume) if args.resume else None,
        "diagnostic_privileged_training": bool(args.diagnostic_privileged_training),
        "training_readiness": "BLOCKED" if readiness.blockers else "READY"}, indent=2), encoding="utf-8")
    env = VecMonitor(RoxVecEnv(args.godot, args.count, env_seed, args.task, args.port, args.focused, args.shaped))
    try:
        if args.evaluate:
            model = PPO.load(args.evaluate, env=env)
            obs = env.reset()
            returns = np.zeros(env.num_envs)
            completed = []
            successes = 0
            while len(completed) < args.episodes:
                action, _ = model.predict(obs, deterministic=True)
                obs, rewards, dones, _ = env.step(action)
                returns += rewards
                for i, done in enumerate(dones):
                    if done:
                        completed.append(float(returns[i]))
                        if len(completed) <= args.episodes:
                            successes += int(env.venv.envs[i].call("get_success")[0])
                        returns[i] = 0
            (args.output / "evaluation.json").write_text(json.dumps({
                "task": args.task, "seed": env_seed, "evaluation_seeds": evaluation_seed_values, "returns": completed[:args.episodes],
                "mean_return": float(np.mean(completed[:args.episodes])),
                "successes": successes, "episodes": args.episodes,
            }, indent=2), encoding="utf-8")
        else:
            model = (PPO.load(args.resume, env=env, verbose=1) if args.resume else
                     PPO("MultiInputPolicy", env, n_steps=32, batch_size=32, seed=args.seed, verbose=1))
            metrics = args.output / "episodes.csv"
            metrics.write_text("steps,return,length\n", encoding="utf-8")
            model.learn(total_timesteps=args.steps, reset_num_timesteps=not bool(args.resume), callback=[
                Metrics(metrics), CheckpointCallback(save_freq=max(32, 256 // args.count),
                    save_path=str(args.output), name_prefix="rox")])
            model.save(args.output / "policy")
    finally:
        env.close()


if __name__ == "__main__":
    main()

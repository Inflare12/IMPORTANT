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
    from .evaluation import held_out_seeds, validate_resume_config
    from .training_readiness import audit_training_sources
except ImportError:  # Support direct execution: python rox/robotics_sim/train.py
    from evaluation import held_out_seeds, validate_resume_config
    from training_readiness import audit_training_sources


class RoxVecEnv(StableBaselinesGodotEnv):
    """One Godot process containing N isolated ROX scenes and one shared PPO policy."""

    def __init__(self, godot: str, count: int, seed: int, task: str, port: int,
                 focused: bool = False, shaped: bool = False):
        self.processes = []
        self.envs = []
        # One Godot process hosts all AGENT-group environments. The upstream
        # GodotEnv reads n_agents from the single Sync handshake.
        self.n_parallel = 1
        self.results = None
        try:
            scene = ("res://robotics_sim/training_batch.tscn" if count > 1
                     else "res://robotics_sim/training.tscn")
            command = [godot, "--path", str(ROOT / "rox"), scene,
                       f"--port={port}", f"--env_seed={seed}",
                       f"--task={task}", f"--count={count}"]
            if focused:
                command.append("--focused")
            if shaped:
                command.append("--shaped")
            proc = subprocess.Popen(command, stdout=subprocess.DEVNULL)
            self.processes.append(proc)
            # A single connection reports count agents from the one Sync node.
            self.envs.append(GodotEnv(env_path=None, port=port, convert_action_space=True))
            if self.envs[0].num_envs != count:
                raise RuntimeError(
                    f"Godot exposed {self.envs[0].num_envs} agents; expected {count}. "
                    "The batch scene and Sync group do not match."
                )
            actual_tasks = self.envs[0].call("get_task")
            actual_focused = self.envs[0].call("get_focused")
            actual_shaped = self.envs[0].call("get_shaped")
            if any(value != task for value in actual_tasks):
                raise RuntimeError(f"Not all ROX agents started task {task!r}: {actual_tasks}")
            if any(bool(value) != focused for value in actual_focused):
                raise RuntimeError("At least one ROX agent started with the wrong control mode.")
            if any(bool(value) != shaped for value in actual_shaped):
                raise RuntimeError("At least one ROX agent started with the wrong reward mode.")
            self._check_valid_action_space()
        except BaseException:
            self.close()
            raise

    @staticmethod
    def _normalise_observation(observation):
        # Godot RL Agents may decode Box observations as float64 even when the
        # declared policy contract is float32. Keep PPO's contract consistent.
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
        # Per-agent seeds are assigned inside the batch scene at instantiation.
        return [seed + i if seed is not None else None for i in range(self.num_envs)]

    def get_successes(self):
        """Return one independently tracked success flag for every ROX instance."""
        values = []
        for env in self.envs:
            values.extend(bool(value) for value in env.call("get_success"))
        return values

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
    parser.add_argument("--count", type=int, default=1, help="Number of ROX agents in one Godot window; values above 1 use the batch scene.")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--port", type=int, default=11008)
    parser.add_argument("--steps", type=int, default=2048)
    parser.add_argument("--checkpoint-every", type=int, default=10000,
                        help="Save a PPO checkpoint after approximately this many environment transitions.")
    parser.add_argument("--output", type=Path, help="Training/evaluation output directory")
    parser.add_argument("--evaluate", type=Path)
    parser.add_argument("--resume", type=Path, help="Initialize training from a compatible PPO checkpoint")
    parser.add_argument("--initialize-only", action="store_true",
                        help="Save a fresh randomly initialized policy without performing PPO updates.")
    parser.add_argument("--episodes", type=int, default=5)
    parser.add_argument("--evaluation-seed", type=int, help="Held-out seed range start; must not overlap training seeds.")
    parser.add_argument("--focused", action="store_true", help="Restrict actions to joints used by this task")
    parser.add_argument("--shaped", action="store_true", help="Add height and pinch rewards for lift tasks")
    parser.add_argument("--diagnostic-privileged-training", action="store_true", help="Explicitly allow diagnostic-only training despite readiness blockers.")
    parser.add_argument("--camera-smoke", action="store_true", help="Launch the requested number of ROX agents in one graphical Godot window and verify every camera tensor; does not train.")
    args = parser.parse_args()
    if args.count < 1 or args.steps < 1 or args.episodes < 1 or args.checkpoint_every < 1:
        parser.error("Counts, steps, episodes and checkpoint interval must be positive.")
    if args.camera_smoke:
        smoke_env = RoxVecEnv(args.godot, args.count, args.seed, args.task, args.port)
        try:
            camera_obs = smoke_env.reset()
            expected_keys = {"top_vision2d", "middle_vision2d", "lower_vision2d"}
            if not expected_keys.issubset(camera_obs):
                parser.error("Godot did not return all three camera observation keys.")
            camera_report = {}
            for key in sorted(expected_keys):
                frame = np.asarray(camera_obs[key])
                if frame.shape != (args.count, 64, 64, 3) or frame.dtype != np.uint8:
                    parser.error(f"{key} has invalid batch shape or dtype: {frame.shape}, {frame.dtype}.")
                spreads = [float(np.std(frame[index])) for index in range(args.count)]
                if any(not np.isfinite(value) or value < 1.0 for value in spreads):
                    parser.error(f"{key} contains a blank or unrendered agent camera: {spreads}.")
                frame_hashes = [__import__("hashlib").sha256(frame[index].tobytes()).hexdigest()
                                for index in range(args.count)]
                if args.count > 1 and len(set(frame_hashes)) < 2:
                    parser.error(f"{key} returned identical frames for every agent; per-agent cameras are not verified.")
                camera_report[key] = {
                    "shape": list(frame.shape[1:]),
                    "dtype": str(frame.dtype),
                    "pixel_std": min(spreads),
                    "sha256": __import__("hashlib").sha256(frame.tobytes()).hexdigest(),
                    "agents": args.count,
                    "unique_agent_frames": len(set(frame_hashes)),
                }
            if len({camera_report[key]["sha256"] for key in sorted(expected_keys)}) != 3:
                parser.error("The three camera streams are identical; camera pose/update integration is not verified.")
            proprio = np.asarray(camera_obs.get("obs"))
            if proprio.shape != (args.count, 22) or proprio.dtype != np.float32 or not np.isfinite(proprio).all():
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
            if policy_action.shape != (args.count, 20) or not np.isfinite(policy_action).all():
                parser.error(f"SB3 policy produced an invalid action tensor: {policy_action.shape}.")
            next_obs, _, _, _ = smoke_model.env.step(policy_action)
            for key in expected_keys:
                expected_shape = smoke_model.observation_space.spaces[key].shape
                if np.asarray(next_obs[key]).shape != (args.count, *expected_shape):
                    parser.error(f"SB3 camera tensor changed shape after a real environment step: {key}.")
            # Send deliberately different actions to every environment and verify
            # each ROX produces its own measurable proprioceptive response.
            probe_baseline = smoke_model.env.reset()
            probe_actions = np.zeros((args.count, 20), dtype=np.float32)
            for index in range(args.count):
                probe_actions[index, 0] = 0.25 + 0.1 * index
                probe_actions[index, 1] = -0.2 - 0.05 * index
            if args.count > 1 and len({tuple(row.tolist()) for row in probe_actions}) != args.count:
                parser.error("Independence probe did not generate unique actions per ROX.")
            for _ in range(8):
                probe_obs, _, _, _ = smoke_model.env.step(probe_actions)
            before_state = np.asarray(probe_baseline["obs"], dtype=np.float32)
            after_state = np.asarray(probe_obs["obs"], dtype=np.float32)
            joint_deltas = np.linalg.norm(after_state - before_state, axis=1)
            if not np.isfinite(joint_deltas).all() or np.any(joint_deltas < 1e-5):
                parser.error(f"At least one ROX did not respond to its individual action: {joint_deltas.tolist()}.")
            unique_deltas = len(set(np.round(joint_deltas, 5).tolist()))
            if args.count > 1 and unique_deltas < 2:
                parser.error("Per-agent action probe produced indistinguishable state changes.")
            camera_report["independent_action_probe"] = {
                "status": "passed",
                "agents": args.count,
                "responsive_agents": int(np.count_nonzero(joint_deltas >= 1e-5)),
                "unique_action_rows": len({tuple(row.tolist()) for row in probe_actions}),
                "unique_state_delta_count": unique_deltas,
                "joint_state_deltas": [float(value) for value in joint_deltas],
            }
            camera_report["sb3_policy_forward_pass"] = {
                "status": "passed",
                "action_shape": list(policy_action.shape),
                "action_finite": True,
                "environment_step": "passed",
                "agents": args.count,
            }
        finally:
            smoke_env.close()
        marker_path = ROOT / "rox" / "robotics_sim" / "camera_training_smoke.json"
        marker_path.write_text(json.dumps({
            "status": "passed",
            "task": args.task,
            "agents": args.count,
            "single_godot_process": True,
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
    if args.initialize_only and (args.evaluate or args.resume):
        parser.error("--initialize-only cannot be combined with --evaluate or --resume.")
    if args.resume:
        config_path = args.resume.parent / "run_config.json"
        if not config_path.exists():
            parser.error("Resuming requires the checkpoint's run_config.json.")
        source = json.loads(config_path.read_text(encoding="utf-8"))
        try:
            validate_resume_config(source, args.task, args.focused, args.shaped)
        except ValueError as exc:
            parser.error(str(exc))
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
        "godot_processes": 1, "scene": "training_batch.tscn" if args.count > 1 else "training.tscn",
        "evaluation_seeds": evaluation_seed_values,
        "resumed_from": str(args.resume) if args.resume else None,
        "diagnostic_privileged_training": bool(args.diagnostic_privileged_training),
        "checkpoint_interval_timesteps": args.checkpoint_every,
        "training_readiness": "BLOCKED" if readiness.blockers else "READY"}, indent=2), encoding="utf-8")
    env = VecMonitor(RoxVecEnv(args.godot, args.count, env_seed, args.task, args.port, args.focused, args.shaped))
    try:
        if args.evaluate:
            model = PPO.load(args.evaluate, env=env)
            obs = env.reset()
            returns = np.zeros(env.num_envs, dtype=np.float64)
            episode_indices = [0] * env.num_envs
            completed: list[dict] = []
            # Collect the requested number of complete episodes, even when it is
            # larger than the number of parallel environments.
            while len(completed) < args.episodes:
                action, _ = model.predict(obs, deterministic=True)
                obs, rewards, dones, _ = env.step(action)
                returns += rewards
                success_flags = env.venv.get_successes()
                for i, done in enumerate(dones):
                    if done:
                        if len(completed) < args.episodes:
                            completed.append({
                                "environment": i,
                                "episode": episode_indices[i],
                                "seed": evaluation_seed_values[i],
                                "return": float(returns[i]),
                                "success": bool(success_flags[i]),
                            })
                        returns[i] = 0.0
                        episode_indices[i] += 1
            final_returns = [item["return"] for item in completed]
            final_successes = [item["success"] for item in completed]
            (args.output / "evaluation.json").write_text(json.dumps({
                "task": args.task, "seed": env_seed, "evaluation_seeds": evaluation_seed_values,
                "requested_episodes": args.episodes,
                "returns": final_returns, "mean_return": float(np.mean(final_returns)),
                "successes": int(sum(final_successes)),
                "success_rate": float(np.mean(final_successes)),
                "episodes": len(final_returns),
                "per_environment": completed,
            }, indent=2), encoding="utf-8")
        else:
            model = (PPO.load(args.resume, env=env, verbose=1) if args.resume else
                     PPO("MultiInputPolicy", env, n_steps=32, batch_size=32, seed=args.seed, verbose=1))
            if args.initialize_only:
                model.save(args.output / "policy")
                (args.output / "initialization_evidence.json").write_text(json.dumps({
                    "status": "fresh_random_policy_initialized",
                    "task": args.task,
                    "seed": args.seed,
                    "environments": env.num_envs,
                    "godot_processes": 1,
                    "checkpoint": "policy.zip",
                    "ppo_updates": 0,
                }, indent=2), encoding="utf-8")
                print("Fresh random policy saved; no training updates were performed.")
                return
            # Save the exact policy state at the start of this training segment.
            model.save(args.output / "starting_policy")
            # Capture actual neural parameters so the run can prove PPO updated them.
            parameters_before = [parameter.detach().cpu().clone()
                                 for parameter in model.policy.parameters()]
            metrics = args.output / "episodes.csv"
            metrics.write_text("steps,return,length\n", encoding="utf-8")
            model.learn(total_timesteps=args.steps, reset_num_timesteps=not bool(args.resume), callback=[
                Metrics(metrics), CheckpointCallback(
                    save_freq=max(1, args.checkpoint_every // args.count),
                    save_path=str(args.output), name_prefix="rox")])
            parameter_delta_sq = 0.0
            for before, after in zip(parameters_before, model.policy.parameters()):
                difference = after.detach().cpu() - before
                parameter_delta_sq += float(np.square(difference.numpy()).sum())
            parameter_delta_l2 = float(np.sqrt(parameter_delta_sq))
            if not np.isfinite(parameter_delta_l2) or parameter_delta_l2 <= 0.0:
                raise RuntimeError("PPO completed without a measurable neural-policy weight update.")
            model.save(args.output / "policy")
            (args.output / "training_evidence.json").write_text(json.dumps({
                "status": "ppo_weights_updated",
                "task": args.task,
                "environments": env.num_envs,
                "godot_processes": 1,
                "requested_timesteps": args.steps,
                "completed_timesteps": int(model.num_timesteps),
                "policy_parameter_delta_l2": parameter_delta_l2,
                "checkpoint": "policy.zip",
                "starting_policy": "starting_policy.zip",
                "resumed_from": str(args.resume) if args.resume else None,
                "metrics": "rollouts.jsonl",
            }, indent=2), encoding="utf-8")
            print(f"PPO weight update verified: L2 delta={parameter_delta_l2:.8g}")
    finally:
        env.close()


if __name__ == "__main__":
    main()

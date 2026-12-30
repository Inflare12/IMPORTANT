# ROX Training Lab

This is an isolated, reproducible first training environment. It does not replace the main robot scene or claim that the physical robot is ready.

## Current task

The Godot 4.6 training project in `Training/` contains a two-joint planar reach task. The policy observes normalized shoulder/elbow angles and target displacement, then sends two continuous joint-velocity actions. The episode ends when the tool reaches the target or the step limit is reached.

The scene is intentionally separate from `Environments_Worlds/world.tscn`. This prevents training experiments from silently changing the main visual prototype.

## Install

From the `rox/` directory, create and activate a Python virtual environment, then run:

```powershell
python -m pip install -e ".[training,rl]"
```

Install Godot 4.6 and ensure `godot --version` works, or pass the executable with `--godot`.

## Train

```powershell
python scripts/train_rox_reach.py --steps 200000 --envs 4 --output .rox/models/rox_reach_ppo
```

The runner creates one private temporary project copy per environment, starts independent Godot processes on separate localhost ports, communicates over JSONL protocol v2, trains PPO in parallel, writes checkpoints, and saves the final model.

## Boundaries

- This is a reach-task baseline, not full mobile-manipulator training.
- The existing main scene's static-body arm hierarchy is not treated as a validated articulated physics model.
- The training environment has no calibrated collision, payload, actuator, sensor-noise, battery, or real-world dynamics model yet.
- Do not transfer this policy to physical hardware. Physical use requires validated kinematics, collision models, actuator limits, independent emergency-stop circuitry, and supervised testing.
- The parallel instances are copies of this reach-task benchmark, not copies of the complete ROX mobile-manipulator model. Demonstrations-to-policy imitation learning remains a follow-on milestone.

# ROX Training Lab

This is an isolated, reproducible first training environment. It does not replace the main robot scene or claim that the physical robot is ready.

## Current task

The Godot 4.6 training project in `Training/` contains a three-arm kinematic mobile-manipulator reach task. The scene procedurally builds ROX’s wheeled chassis, rotating capsule upper module, open payload pocket, antenna camera, two 5-DOF upper arms, and one 4-DOF floor arm. The policy observes three normalized base pose values, 15 normalized joint angles (turret plus 14 arm joints), three end-effector target offsets, and a one-hot active-arm indicator (30 values total), then sends 18 continuous actions for base translation, base yaw, turret yaw, and all arm joints. The episode ends when the tool reaches the target or the step limit is reached.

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

The runner creates one private temporary project copy per environment, starts independent Godot processes on separate localhost ports, communicates over JSONL protocol v2, trains PPO in parallel, writes checkpoints, and saves the final model. Each rollout can optionally be recorded as an audited ROX episode dataset by passing `dataset_root` to `GodotReachEnv`.

## Evaluate\n\n```powershell\npython scripts/evaluate_rox_policy.py --model .rox/models/rox_reach_ppo.zip --episodes 30\n```\n\nThe evaluation report includes success rate, steps, final target distance, and reward for each episode.\n\n## Boundaries

- This is a three-arm kinematic reach baseline; base navigation, contact/grasp physics, and payload dynamics are not trained yet.
- The existing main scene's static-body arm hierarchy is not treated as a validated articulated physics model.
- The training environment is a kinematic simulation: base movement has no obstacle collision, and grasp/contact, payload, actuator, sensor-noise, battery, and real-world dynamics are not modeled yet.
- Do not transfer this policy to physical hardware. Physical use requires validated kinematics, collision models, actuator limits, independent emergency-stop circuitry, and supervised testing.
- The parallel instances are copies of the three-arm reach benchmark, not full physical digital twins. Demonstrations-to-policy imitation learning remains a follow-on milestone.

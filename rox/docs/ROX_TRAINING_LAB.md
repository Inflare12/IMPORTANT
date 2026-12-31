# ROX Training Lab

This is an isolated, reproducible first training environment. It does not replace the main robot scene or claim that the physical robot is ready.

## Current task

The Godot 4.6+ training project in `Training/` contains a three-arm kinematic mobile-manipulator reach task in a 30 m × 30 m collision-backed floor. It includes 13 seeded layouts, including larger warehouse, hospital, and classroom layouts. The robot-mounted virtual camera follows the chassis, and the 2D LiDAR uses physics-space raycasts (up to 6 m). The scene procedurally builds ROX’s wheeled chassis, rotating capsule upper module, open payload pocket, antenna camera, two 5-DOF upper arms, and one 4-DOF floor arm. The policy observes three normalized base pose values, 15 normalized joint angles (turret plus 14 arm joints), three end-effector target offsets, and a one-hot active-arm indicator (30 values total), then sends 18 continuous actions for base translation, base yaw, turret yaw, and all arm joints. The episode ends when the tool reaches the target or the step limit is reached.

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

## Evaluate

```powershell
python scripts/evaluate_rox_policy.py --model .rox/models/rox_reach_ppo.zip --episodes 30
```

The evaluation report includes success rate, steps, final target distance, and reward for each episode.

## Interactive voice and vision session

Install the optional local backends:

```powershell
python -m pip install -e ".[speech,vision,rl]"
```

Start the simulator with a local Vosk model, local YOLO `.pt` weights, and a local Ollama model already installed:

```powershell
python scripts/rox_interactive.py --godot "C:\\Path\\To\\Godot_v4.8-stable_win64_console.exe" --voice --tts --vosk-model ".rox/models/vosk-model-small-en-us-0.15" --vision-model ".rox/models/rox_vision_best.pt" --ollama-model "qwen2.5:1.5b"
```

Say `ROX` before each spoken command. Examples: `ROX, what objects can you see?`, `ROX, status`, `ROX, navigate to x=4 z=-3`, and `ROX, stop`. The camera detector runs only when a valid local YOLO weights file is supplied; no weights are silently downloaded. If the optional detector is omitted, the voice assistant must report that object detection is unavailable. The camera frame and YOLO detections are real inference inputs/outputs; simulator state and LiDAR remain separately labelled sensor sources.

## Boundaries

- PPO remains a three-arm reach baseline; the expanded environment does not mean that PPO has learned navigation or object manipulation.
- The existing main scene's static-body arm hierarchy is not treated as a validated articulated physics model.
- Base navigation is a separate LiDAR/A-star simulation pipeline using simulator pose as ground truth; it is not SLAM or learned navigation. The reach policy does not train navigation. Grasping uses a simplified verified overlap/attachment model, not realistic finger contact forces or slip. Payload, actuator, sensor-noise, battery, and real-world dynamics are not fully modeled.
- Do not transfer this policy to physical hardware. Physical use requires validated kinematics, collision models, actuator limits, independent emergency-stop circuitry, and supervised testing.
- The parallel instances are copies of the three-arm reach benchmark, not full physical digital twins. Demonstrations-to-policy imitation learning remains a follow-on milestone.

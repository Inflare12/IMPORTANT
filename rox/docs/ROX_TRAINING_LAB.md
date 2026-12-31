# ROX Training Lab

This is an isolated, reproducible first training environment. It does not replace the main robot scene or claim that the physical robot is ready.

## Current task

The Godot 4.6+ training project in `Training/` contains a three-arm kinematic mobile-manipulator reach task in a 30 m × 30 m collision-backed floor. It includes 13 seeded layouts, including larger warehouse, hospital, and classroom layouts. The robot-mounted virtual camera follows the chassis, and the 2D LiDAR uses physics-space raycasts (up to 6 m). The scene procedurally builds ROX’s wheeled chassis, rotating capsule upper module, open payload pocket, antenna camera, two 5-DOF upper arms, and one 4-DOF floor arm. The policy observes three normalized base pose values, 15 normalized joint angles (turret plus 14 arm joints), three end-effector target offsets, and a one-hot active-arm indicator (30 values total), then sends 18 continuous actions for base translation, base yaw, turret yaw, and all arm joints. The episode ends when the tool reaches the target or the step limit is reached.

The scene is intentionally separate from `Environments_Worlds/world.tscn`. This prevents training experiments from silently changing the main visual prototype.

## Install

From the `rox/` directory, create and activate a Python virtual environment, then run:

```powershell
python -m pip install -e ".[training,rl,vision,speech]"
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

## Vision dataset, detector, and visual PPO training

The vision pipeline has three distinct stages. First, Godot's rendered camera produces PNG images. The simulator's calibrated target projection is used **only to create YOLO training labels**; it is not passed to the detector at inference time. Second, YOLO is trained from those local images. Third, PPO is trained with a six-value observation derived only from live YOLO detections (normalized target centre, box size, confidence, and presence). The PPO reward still uses Godot's privileged reach-distance feedback; this is a simulation training signal, not a sensor observation.

Use a Godot GUI executable for camera data generation and visual-policy training. A headless Godot process cannot provide the rendered camera frames required by this pipeline.

```powershell
python scripts/generate_vision_dataset.py --godot "C:\Path\To\Godot_v4.8-stable_win64.exe" --samples 300
python scripts/train_vision.py --data ".rox/datasets/rox_target/dataset.yaml" --weights ".rox/models/yolov8n.pt" --minutes 10
python scripts/train_visual_policy.py --godot "C:\Path\To\Godot_v4.8-stable_win64.exe" --vision-model ".rox/runs/vision/rox_target/weights/best.pt" --minutes 10
```

The `--weights` argument must point to an existing local YOLO base model; the scripts do not silently download weights. If the dataset generator reports too few positive labels, inspect the Godot camera framing and increase `--samples`. Training output paths are printed by the scripts; use the exact `best.pt` path printed by YOLO for the visual-policy stage.

## Interactive voice and vision session

Start the simulator with local Vosk, trained YOLO weights, the visual PPO policy, and an installed local Ollama model:

```powershell
python scripts/rox_interactive.py --godot "C:\Path\To\Godot_v4.8-stable_win64.exe" --model ".rox/models/rox_visual_ppo.zip" --voice --no-wake-word --tts --vosk-model ".rox/models/vosk-model-small-en-us-0.15" --vision-model ".rox/runs/vision/rox_target/weights/best.pt" --ollama-model "qwen2.5:1.5b"
```

Wake-word gating is disabled by `--no-wake-word`; speak commands normally. Examples: `what objects can you see?`, `status`, `navigate to x=4 z=-3`, `remember that the blue target is called training target`, `what do you remember about the blue target`, and `stop`. Explicit notes are persisted locally in `.rox/memory.jsonl` and relevant matching notes are supplied to ROX's local LLM for answers. The visual PPO model receives only current YOLO camera detections. The existing 30-value PPO model remains a separate simulator-state reach baseline. Camera capture waits for a rendered frame; headless mode is for non-visual simulation tests only.

## Boundaries

- PPO remains a three-arm reach baseline; the expanded environment does not mean that PPO has learned navigation or object manipulation.
- The existing main scene's static-body arm hierarchy is not treated as a validated articulated physics model.
- Base navigation is a separate LiDAR/A-star simulation pipeline using simulator pose as ground truth; it is not SLAM or learned navigation. The reach policy does not train navigation. Grasping uses a simplified verified overlap/attachment model, not realistic finger contact forces or slip. Payload, actuator, sensor-noise, battery, and real-world dynamics are not fully modeled.
- Do not transfer this policy to physical hardware. Physical use requires validated kinematics, collision models, actuator limits, independent emergency-stop circuitry, and supervised testing.
- The parallel instances are copies of the three-arm reach benchmark, not full physical digital twins. Demonstrations-to-policy imitation learning remains a follow-on milestone.

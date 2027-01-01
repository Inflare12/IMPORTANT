# ROX external component selection

Status: engineering selection, not an integration or performance claim.
Target branch: `fix/rox-policy-no-scripted-staging`.

## Non-negotiable system boundary

- Keep `rox/Robot/rox.tscn` and the current Godot robot model as the visual and articulated-robot source of truth.
- Keep Godot as the first training simulator. Do not replace its scene or physics with another simulator during this milestone.
- Learned models must own perception, task decisions, planning, and motion. Deterministic code is limited to explicit safety constraints, command validation, watchdogs, collision stops, and emergency stop.
- Never feed simulator target coordinates, target velocities, contacts, or annotation labels to a deployed policy.
- Ground-truth simulator state may be used by an isolated dataset annotator and evaluator, never by the policy observation path.
- No learned checkpoint is called capable until it passes held-out evaluation with its exact observation pipeline.

## Selected external building blocks

| Component | Selection | License / role | Integration decision |
|---|---|---|---|
| RL algorithm | [Stable-Baselines3](https://github.com/DLR-RM/stable-baselines3) | MIT; PPO implementation already used by ROX | Keep the existing PPO dependency and training workflow. Do not add a second RL framework yet. |
| Environment API | [Gymnasium](https://github.com/Farama-Foundation/Gymnasium) | MIT; standard environment API | Use as the contract for a future Python-facing ROX environment adapter, after camera observations are available. |
| Godot bridge | Existing vendored [Godot RL Agents](https://github.com/edbeeching/godot_rl_agents) | MIT according to upstream package documentation | Keep the existing bridge; do not duplicate the other copies found in the repository. Verify the vendored revision before upgrades. |
| Camera geometry | [OpenCV](https://github.com/opencv/opencv) | Apache-2.0 for OpenCV 4.5+ | Keep for image decoding, calibration utilities, and geometric validation. Geometry is not a substitute for learned visual perception. |
| Object detector candidate | [Official RT-DETR](https://github.com/lyuwenyu/RT-DETR) | Apache-2.0 repository; includes PyTorch and Paddle implementations | Preferred first detector candidate because the project may later be commercial. Benchmark the PyTorch path on ROX's actual camera frames before committing to it. |
| Alternative detector | [Ultralytics](https://github.com/ultralytics/ultralytics) | AGPL-3.0; separate Enterprise licensing route | Do not silently make this the product dependency. Existing ROX/Roux YOLO wrapper is useful for experiments, but deployment and distribution require a deliberate license decision. |
| Future navigation | [Nav2](https://github.com/ros-navigation/navigation2) | Mixed package licenses; package-level audit required | Defer until ROX has a stable camera/odometry/command interface. Nav2 is a ROS 2 stack, not a drop-in Godot plugin. |
| Alternate physics research | [MuJoCo](https://github.com/google-deepmind/mujoco) | Apache-2.0 | Optional independent physics benchmark later; not a replacement for the current Godot robot scene. |

## Why the current camera-learning milestone comes first

The audited code currently has a training/deployment mismatch:

1. `agent.gd:get_obs()` includes exact simulator target position and lower-effector position.
2. `perception.py:observe()` uses HSV thresholding and connected components for the ordinary red-block path.
3. `perception.py:semantic_scene()` calls the existing YOLO wrapper, but it is not connected to the PPO observation path.
4. `world.gd` only creates the camera SubViewports when `training == false` and the display is not headless.
5. `policy.py` currently builds its 25-value observation from a camera-derived target estimate plus exact simulator effector state.

Therefore, a detector upgrade alone would not make ROX camera-trained. The simulator training environment and deployment policy must consume the same versioned camera-derived observation schema.

## Required implementation order

### 1. Camera capture and annotation isolation

- Add a dedicated graphical capture mode; do not assume headless rendering produces camera frames.
- Capture actual PNGs from ROX's top, middle, and lower cameras.
- Keep simulator ground truth behind a capture-only annotation operation, unavailable to normal policy clients.
- Project the actual target geometry into each camera image; mark fully occluded or invalid projections as ignored rather than inventing boxes.
- Record camera calibration, episode/seed, scene configuration, and capture software version with every sample.
- Split by episode/seed, not by adjacent frames.

### 2. Detector benchmark

- Train the RT-DETR PyTorch candidate on the captured ROX dataset.
- Compare against the existing YOLO wrapper only as an experimental baseline, with its license implications documented.
- Measure per-camera precision, recall, mAP, false positives, missed detections, inference latency, and calibrated position error.
- Keep a held-out test set untouched until final evaluation.

### 3. Observation contract

Create a versioned schema containing only:
- per-camera detection-present flag;
- normalized bounding-box centre and dimensions;
- detector confidence;
- calibrated relative position and uncertainty when geometry is valid;
- explicit missing-detection values;
- robot proprioception/joint state available to the deployed robot.

Do not include target world/chassis coordinates from the simulator, target velocity, simulator contacts, reward state, success flags, or annotation labels.

### 4. Camera-derived RL

- Make the same detector and observation builder serve both training and deployment.
- Train PPO only after the environment can prove it supplied camera-derived observations.
- Randomize physically valid target poses, camera conditions, lighting, backgrounds, and distractors.
- Evaluate on held-out episodes and visual conditions.
- Store detector hash, policy hash, schema version, seed ranges, dependency versions, and evaluation metrics with every checkpoint.

### 5. Navigation and manipulation expansion

Only after camera-derived reaching/grasping is validated:
- add learned mobile navigation and base/arm coordination;
- evaluate collision avoidance and recovery separately;
- introduce ROS 2/Nav2 through a documented adapter if real sensor and odometry interfaces justify it;
- validate every learned controller in simulation before any physical testing.

## Safety and release gates

- The learned policy never bypasses joint limits, collision protection, watchdogs, or emergency stop.
- A lost, stale, low-confidence, or geometrically inconsistent detection must cause a safe stop or a learned uncertainty-aware response that remains inside the safety envelope.
- No deterministic task script may take over when a learned policy fails.
- Keep simulation-only success verification separate from policy inputs.
- Never claim physical readiness from simulation tests alone.

## Verification status at this commit

This file records component selection and the implementation plan only. It does not claim that RT-DETR has been installed, trained, benchmarked, or integrated; that camera data has been collected; that PPO has been retrained on camera observations; or that ROX has passed real-world testing.

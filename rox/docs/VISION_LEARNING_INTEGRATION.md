# ROX camera-learning integration audit

Date: 2027-01-01
Target branch: `fix/rox-policy-no-scripted-staging`

## Decision

Use **detector-assisted reinforcement learning** as the first camera-learning milestone. Train a ROX-specific object detector on labelled images rendered by the existing ROX simulator, then train the policy using only detector outputs and robot proprioception. Do not use simulator target coordinates as policy observations.

This is the smallest honest path from the current code to camera-based learning. Raw-pixel RL remains a later experiment after the visual pipeline is measured.

## Repository reuse audit

### Reusable

- `Other data/Roux/AI/object_detector.py` is a small Ultralytics YOLO inference wrapper. The current `rox/robotics_sim/perception.py` already imports it for `semantic_scene()`.
- `rox/robotics_sim/perception.py` already has camera frame decoding, camera calibration, projection, multi-camera ray triangulation, and a perception result type. These are useful infrastructure, but its normal `observe()` path is HSV red segmentation, not learned detection.
- `godot_rl_agents-main/godot_rl_agents-main` provides the existing Godot-to-Python RL bridge and Stable-Baselines3 integration. Its README documents support for sensors and multiple RL backends.
- `The 2026 end/RoboArmProject` contains another copy of the Godot RL Agents/plugin material. Do not duplicate it into the active ROX tree; the current upstream dependency is already vendored under `external/godot_rl_agents`.

### Not reusable as a trained vision model

- The Roux detector defaults to `yolov8n.pt`, the generic pretrained model. No evidence in the inspected source establishes that it was trained to recognize ROX's simulated red block.
- Roux's camera wrapper only reads a local webcam; it is not a calibrated multi-camera simulator interface.
- Roux's conversational brain, memory, and voice modules do not solve the camera-to-control observation mismatch.
- The separate `Other data/Rox` project is a desktop robotics-engineering assistant, not a trained embodied-robot policy or a replacement for the ROX simulator.

Therefore, reuse the detector wrapper and calibration concepts, not claims of existing trained ROX vision.

## Verified current mismatch

1. `agent.gd:get_obs()` sends exact simulator target coordinates, exact end-effector coordinates, and joint angles to PPO.
2. `world.gd` does not create camera SubViewports when `training` is true. The PPO environment therefore cannot currently train from rendered camera frames.
3. `perception.py:observe()` uses HSV thresholds and connected components for the normal red-block path.
4. `perception.py:semantic_scene()` invokes YOLO, but this is a separate inspection path and does not feed PPO.
5. Deployment uses camera-derived target coordinates in `policy.py`, so training and deployment observations are not equivalent.
6. The current `Coordinator.run()` includes hand-authored task execution sequences. Those must not be treated as learned policy behavior or used as a hidden fallback.

## Required implementation sequence

### A. Build a real ROX detector dataset

- Add an explicitly named simulation dataset-capture mode.
- Capture actual PNG frames from the existing top, middle, and lower cameras.
- Generate labels from simulator ground truth **only for dataset annotation**; never expose those labels or exact target coordinates to the deployed policy.
- Randomize target pose, camera pose, lighting, background/material appearance, and distractor objects within physically valid ranges.
- Save train/validation/test splits by episode or random seed, not adjacent frames, to reduce leakage.
- Record camera calibration and simulator seed alongside each sample.

### B. Train and validate the detector

- Fine-tune a documented YOLO model on the ROX dataset.
- Keep a held-out test split never used for training or threshold selection.
- Report precision, recall, mAP, false positives, missed detections, and position-estimation error separately by camera and condition.
- Do not use a generic COCO checkpoint as proof of RedBlock detection.

### C. Replace the PPO observation contract

Use the same detector pipeline in training and deployment. The policy input should contain normalized detector measurements (per camera: detection-present flag, normalized box centre/size, confidence, and calibrated relative position with uncertainty) plus robot joint/proprioceptive state. Missing detections must be represented explicitly. Do not include target ground-truth position, target velocity, contact state, or simulator-only labels in policy observations.

A camera-based observation contract must be versioned and validated in both Godot training and Python deployment before training starts.

### D. Train and evaluate honestly

- Train with camera observations and randomized environments.
- Evaluate on held-out seeds and visual conditions.
- Compare against a simple non-learning baseline only as a benchmark, never as a runtime fallback.
- Save model, detector version, observation schema, seed ranges, dependency versions, and evaluation metrics together.
- A checkpoint is not considered camera-trained unless its recorded training environment actually supplied camera-derived observations.

## Current limitations and verification boundary

This audit is based on tracked source files at the target branch. It does not prove that a local Godot graphical camera run, custom detector training, or a new PPO experiment has completed. The existing test results (39 passed, 4 skipped; simulation tests 8 passed) predate this camera-learning implementation and must not be represented as validation of it.

No robot hardware, physical camera, LiDAR, or real-world navigation test is claimed here.

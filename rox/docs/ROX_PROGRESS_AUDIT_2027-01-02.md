# ROX progress and training-readiness audit

Audit date: 2027-01-02
Branch: `feat/rox-rebuild-parallel-training`
Audited head before this audit: `7c53f172acfe403938ab33e9ce8035d5da16880b`
CI trigger update: `863539d6e825b2de5a789c1bf1cce759e6dec2f2`

## Source-level capabilities found

- Separate Godot 4.6 training project and newline-delimited localhost TCP bridge.
- Python Gymnasium environment with an 18-value action contract and 30-value privileged reach observation.
- PPO reach-training script with parallel Godot workers, checkpoints, seeds and wall-clock limits.
- LiDAR physics-ray sensor, scan-to-grid navigation and bounded A* navigation executor.
- YOLO vision training pipeline that requires local weights and a local dataset.
- Camera-detection observation wrapper that keeps the 30-value simulator state out of the policy observation.
- Parallel visual PPO runner using separate Godot workers and a shared PPO policy.
- Gripper overlap checks and simulator state/scene observation endpoints.
- Expanded tests for bridge, observations, navigation, vision wrapper, LiDAR and simulator behavior.

These are source-level findings. They do not establish that the simulator starts, tests pass, training converges, or a checkpoint performs well.

## Important limitations

1. The main PPO benchmark is reach-to-target, not full mobile manipulation.
2. The reach policy receives simulator target-relative state; it is not a camera-grounded general-purpose policy.
3. The visual PPO path needs a trained local YOLO checkpoint and a dataset whose labels include `training_target`.
4. The visual policy receives a compact YOLO bounding-box vector, not raw images or a general semantic scene representation.
5. The simulator's grasp attaches the target kinematically after overlap; it does not simulate realistic finger forces, friction or slip.
6. The documented navigation executor uses A* and simulator pose; it is not a learned navigation policy and is not evidence of real-world localization.
7. No evidence in this audit establishes a successful held-out training evaluation or a validated deployable checkpoint.
8. No GitHub Actions run or passing status was returned for the CI-trigger update. CI is therefore not marked passed.

## CI change

The ROX CI workflow now includes `feat/rox-rebuild-parallel-training` in its push branches, in addition to `main`. The workflow installs project extras, compiles Python, starts the main Godot project headlessly, exercises the Godot training bridge, and runs pytest.

The change is committed, but no workflow run was returned at audit time. Do not treat it as a successful test run.

## Training path available now

For the current reach benchmark, install the training and PPO dependencies, then run `scripts/train_rox_reach.py` with Godot 4.6. This is the most direct training path because it does not require a pre-trained YOLO detector.

The parallel visual PPO runner is a separate, later path. It requires a local `.pt` detector trained for the `training_target` class and a working GUI renderer for each worker.

## Completion assessment

ROX has substantial engineering infrastructure, but the key end-to-end acceptance evidence is still missing: successful simulator/bridge execution, passing CI, trained checkpoint evaluation, learned perception validated on held-out scenes, and a real manipulation task with physically meaningful grasp/release behavior.

**Do not claim 60% completion from code volume or the existence of training scripts.** A revised percentage should be calculated only after running the simulator and tests and recording actual training/evaluation metrics.

## Next acceptance gates

1. Obtain a passing Godot + pytest CI run on this branch.
2. Run a short one-worker Godot/PPO smoke test; verify clean startup, reset, step, checkpoint save and clean shutdown.
3. Run a controlled reach benchmark across held-out seeds and report success rate, mean episode length and failures.
4. Only then train longer or begin visual-policy training with a validated detector dataset.
5. Add physically meaningful grasp, carry and release mechanics before claiming manipulation completion.

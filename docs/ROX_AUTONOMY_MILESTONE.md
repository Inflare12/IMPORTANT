# ROX autonomy milestone

Status: **NOT COMPLETE**

This milestone is accepted only when the integrated robot passes repeatable,
held-out simulation evaluations. A passing software test suite alone is not
autonomy evidence.

## Required capabilities

1. Perceive objects and relevant obstacles from the three camera streams.
2. Maintain a consistent world/chassis coordinate estimate while the chassis
   and camera-bearing arms move.
3. Select and sequence tasks from user intent without a scripted task executor.
4. Learn navigation and obstacle-aware motion rather than using A* or fixed
   approach/staging sequences as task execution.
5. Learn arm reaching, grasping, lifting, carrying and placement.
6. Coordinate the chassis, torso and all three arms.
7. Detect uncertainty, target loss, failed grasps and unsafe states, then stop
   or request help instead of reporting success.
8. Preserve deterministic joint limits, collision protection, command expiry
   and emergency stop as safety protections only.

## Acceptance tests

- At least 90% success over 100 held-out episodes per task, using at least
  10 seeds and randomized object poses, orientations and obstacle layouts.
- Full pick-and-place: at least 90% success over 100 held-out episodes, with
  independent verification of grasp retention, lift height, release and final
  object pose.
- No scripted staging, fixed pose sequences, hard-coded object coordinates or
  deterministic task fallback in the deployed task path.
- Camera-grounded deployment observations must match the policy's documented
  training observation contract. Privileged simulator state may be used for
  training labels/rewards and independent evaluation, but not leaked into the
  deployed policy observation.
- Safety tests must demonstrate joint-limit enforcement, collision stops,
  command timeout and emergency-stop behavior.
- Report mean success, confidence intervals, failures by category, seeds,
  checkpoint hashes and exact commands. Keep training and held-out evaluation
  data separate.

## Current known gaps

- Previous recorded evaluations: reach 6/10, navigation 3/10 and lift 0/10.
  These are far below the acceptance threshold.
- Existing training uses privileged simulator observations; visual deployment
  uses camera detections. The distribution gap remains to be closed.
- The prior deployment path included a deterministic vision-guided staging
  loop. That loop has been removed from `policy.py`; the learned policy now
  receives a camera-derived target transformed into the chassis frame.
- The simulator state API now exposes the chassis basis for that coordinate
  conversion. The new conversion tests have been added but require execution
  in the project environment.
- Existing heuristic task execution in `control.py` remains legacy code and
  must not be treated as evidence of learned autonomy. It must be removed from
  the deployed task path before this milestone can pass.
- Real hardware behavior is unverified.

## Current engineering rule

Do not label ROX autonomous or increase its completion percentage based on
source changes alone. Update this document only when corresponding tests and
held-out evaluation artifacts exist.


## Latest implementation update

The assistant executor now fails closed for `navigate`, `pick`, and `place`: it refuses to invoke the legacy scripted coordinator path and makes no simulator command. `inspect` and `scene` remain available as observation-only tasks. This is an intentional safety gate, not a claim of increased autonomy. The learned-policy CLI remains separate; it still requires compatible trained checkpoints and measured evaluation before deployment. The new fail-closed regression tests have been added but must be run in the project environment before their result can be claimed.


### Grasp verification correction

The learned runtime now accepts a `grasp` task only when both independently monitored lower-gripper fingers report contact with the block and the visual target-to-effector distance is within 0.18 m. One-finger contact is not treated as a successful grasp. Regression tests cover one-sided, missing, and non-block contact. These tests are committed but have not yet been executed in the Godot/Python project environment.


### Deployment observation contract

The non-placement learned runtime now builds its observation through one validated function: 3 normalized target coordinates, 3 normalized lower-effector coordinates, then 19 normalized joint values in the same order as `agent.gd:get_obs()` (torso, right arm, left arm, lower arm). The runtime rejects non-finite state and checkpoint shape mismatches. Regression tests cover ordering/shape, clipping and invalid joint values. The Godot `place` training task adds four goal/state values (29 total), while the current camera-grounded runtime remains a 25-value contract and explicitly rejects that checkpoint rather than silently feeding an incompatible vector. Learned placement therefore remains unsupported in deployment.


### Post-action verification correction

Learned-policy success checks now request a fresh simulator state after each action. Reach and navigation additionally re-detect the target and recompute its chassis-frame position before checking tolerance; grasp checks fresh two-finger contact and a fresh target/effector distance; lift checks fresh contact, lift verification and visual presence. This removes success decisions based solely on the pre-action observation. It does not resolve the larger privileged-training versus camera-deployment gap, and no performance claim is made.


### Held-out evaluation seed isolation

Checkpoint evaluation now requires its training `run_config.json`, chooses an evaluation seed range disjoint from the recorded training environment seeds, and records the exact evaluation seed list in both run configuration and `evaluation.json`. An explicit `--evaluation-seed` can override the default, but overlapping seed ranges are rejected. Pure helper tests cover disjoint ranges, overlap rejection, invalid counts and negative seeds. This makes evaluation setup auditable; it does not itself prove policy performance or camera-only learning.


### Training readiness gate (current status: BLOCKED)

The training entrypoint now runs a source-level readiness audit before launching environments. It rejects the current training contract because `agent.gd` supplies privileged simulator target/effector coordinates and `world.gd` does not create camera viewports in training mode. The only bypass is the explicitly named `--diagnostic-privileged-training` option; runs using it are labelled `diagnostic_privileged_training: true` and `training_readiness: BLOCKED` in their run metadata. This bypass is for debugging the existing simulator pipeline only and is not a valid route to the requested ROX autonomy training.

The gate is deliberately conservative. It does not claim that camera-based learning, end-to-end perception, learned task planning, or real-robot readiness has been completed. The next required implementation is a shared camera observation contract consumed by both training and deployment, followed by actual execution and held-out evaluation.


### Camera-policy integration (source implemented; runtime not yet verified)

The PPO observation now includes three rendered RGB camera tensors (top, middle, lower), downsampled to 64×64, plus a 22-value proprioceptive vector. The target's privileged simulator position has been removed from the policy observation. The deployment policy now requests the same three camera tensors and proprioception before inference. The Godot RL Agents upstream protocol supports image observations through keys containing `2d`; the vendored upstream decoder converts the hexadecimal byte payload into uint8 image tensors.

Training no longer launches Godot with `--headless`, and the training scene creates continuously updated camera viewports when a graphical renderer is available. This means training environments require a working graphical Godot renderer and will open windows. The source-level readiness audit now checks the shared camera/proprioception contract, and training remains blocked until a real Godot camera smoke test is run and recorded as `rox/robotics_sim/camera_training_smoke.json`. Do not bypass this gate for genuine training. The explicit diagnostic bypass remains only for simulator debugging.

Task-restricted `--focused` training is also rejected outside diagnostic mode. Placement training remains blocked until deployed placement success verification is implemented. No claim of learned visual performance is made until the camera smoke test and held-out task evaluations pass.


Camera smoke-test command (Windows PowerShell, from the repository root):

```powershell
python -m rox.robotics_sim.train --camera-smoke --godot "E:\Desktop\Desktop\Godot.exe" --task reach
```

This launches one non-headless Godot training scene, checks that all three 64×64 RGB tensors arrive as nonblank, distinct uint8 observations, validates the 22-value proprioception and 20-value action contracts, constructs the same SB3 MultiInputPolicy used for training, runs its CNN forward pass, and sends one predicted action through a real environment step. It writes local smoke evidence only if the full round trip passes. It does not train a policy. Only after it passes should genuine training be attempted; the training launcher will otherwise refuse to start.


### Stronger visual-RL smoke gate

The camera smoke test now validates more than image presence: all three camera frames must be nonblank and distinct; the 22-value proprioception and 20-value continuous action contracts must match; Stable-Baselines3 must construct the same `MultiInputPolicy` used by training, execute its visual CNN forward pass, and send a predicted action through one live Godot environment step. The readiness audit requires this evidence. This verifies the sensor-to-policy-to-action plumbing, not learning progress, task success, or sim-to-real transfer.

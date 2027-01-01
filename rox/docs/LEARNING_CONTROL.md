# ROX Learning-Control Architecture

## Non-negotiable design principle

ROX must learn how to perform tasks. Hand-written task scripts, fixed joint sequences, and hand-coded approach trajectories are temporary baselines for debugging only; they are not the target autonomy stack.

Deterministic code remains responsible for safety boundaries: emergency stop, joint and velocity limits, collision constraints, command validation, watchdogs, and operator permissions. It must not choose the robot's task movements.

## Current implementation audit (2027-01-01)

The current runtime is a hybrid prototype, not yet a learning-driven robot:

- `assistant.py` uses an LLM to select task labels and short sequences.
- `control.py` performs pick, approach, IK, grasp, lift, and place through hand-written logic.
- `policy.py` can load a PPO checkpoint, but only when launched explicitly with `--policy`.
- The ordinary text/voice path does not invoke the PPO policy.
- `agent.gd` trains PPO with simulator-state observations (target and effector positions, joint state, and simulator feedback). This is privileged simulation training, not camera-only end-to-end learning.
- The policy runner reconstructs a similarly shaped observation from camera-based target estimates and robot state. This is a useful first sim-to-deployment bridge, but it needs explicit observation-parity tests and evaluation under perception noise.
- The primary red-block detector in `perception.py` is HSV colour segmentation plus connected components, not a learned vision model. The separate YOLO semantic-scene path does not currently replace the primary motion detector.
- Policies are task-specific. A successful reach/grasp/lift checkpoint is not automatically a general mobile-manipulation policy.
- The current repository listing does not establish that a trained checkpoint is available. A policy implementation is not evidence of a trained or capable policy.

## Target runtime

```
User intent
    |
Language model: interpret intent, ask/resolve ambiguity, propose goal
    |
Task/goal representation (objects, desired outcome, constraints)
    |
Learned perception + state estimation
    |
Learned policy: observations -> continuous actuator targets
    |
Safety supervisor (independent, non-learning)
    |
RobotController -> simulator / later hardware adapter
    |
New observations + outcome verification
    |
Experience buffer -> evaluated training updates
```

The language model must not generate joint angles or replace the motion policy. The learned policy chooses motion from observations. The safety supervisor may reject unsafe actions but must not secretly substitute a scripted trajectory.

## Learning roadmap

### Stage 1 — Establish a trustworthy policy contract

1. Define one versioned observation schema shared by training and inference.
2. Define coordinate frames and units explicitly (chassis-relative metres, radians, normalized action range).
3. Add tests proving training and inference use the same feature order, normalization, missing-value handling, and action-to-joint mapping.
4. Add camera noise, occlusion, lighting, pose variation, and sensor delay to training/evaluation.
5. Log observation, action, reward, termination reason, policy version, and safety interventions per episode.

### Stage 2 — Learn manipulation

1. Train reach, grasp, and lift as curriculum stages, then fine-tune a combined policy.
2. Use randomized object pose, mass/friction, camera pose, and starting arm configuration.
3. Reward stable two-finger grasp and sustained lift, not merely incidental body contact or a single-frame height threshold.
4. Evaluate on held-out seeds and perturbations. Report success rate, drops, collisions, and safety interventions.
5. Do not label the policy capable until it passes held-out evaluation.

### Stage 3 — Learn mobile manipulation

1. Train base navigation and arm control together after manipulation primitives are stable.
2. Use visual observations and proprioception; do not feed privileged target coordinates to the deployed policy.
3. Randomize walls, obstacles, target positions, and lighting.
4. Test unseen layouts and recovery from target loss.
5. Keep the safety supervisor independent and measure how often it intervenes.

### Stage 4 — Continual improvement

- Save immutable episode datasets and checkpoint metadata.
- Train offline from approved demonstrations and successful/failed episodes.
- Evaluate candidate checkpoints against a fixed regression suite before promotion.
- Never let an online update replace the active policy without evaluation and rollback.
- Keep human approval for training-data collection and checkpoint promotion.

## Acceptance criteria

A learned task is accepted only when:

- the exact checkpoint and training configuration are recorded;
- the observation contract matches between training and inference;
- evaluation uses held-out seeds and randomized conditions;
- success is measured over repeated episodes, not one demonstration;
- drops, collisions, target-loss recovery, and safety interventions are reported;
- a missing or incompatible checkpoint causes an explicit error, never a silent fallback to scripted motion.

## Immediate next engineering milestone

Build the shared observation/action contract and parity tests first. Then run a small, reproducible PPO curriculum in Godot and evaluate it on held-out randomized scenes. Only after that should the ordinary assistant route supported motion tasks through a learned policy. Until a checkpoint passes those tests, the current deterministic controller must be labelled **baseline/debug mode**, not autonomous intelligence.

## Runtime routing correction (2027-01-01)

- The language planner now routes from the current user request without injecting old task-result memories into the classification prompt. Historical failures must not be repeated as if they were the result of a new request.
- The planner prompt explicitly distinguishes object-manipulation intent (pick) from observation-only intent (inspect) across natural paraphrases. This improves language routing; it is not learned motor control.
- Conversation responses are labelled separately from physical task results, so a conversational reply cannot be mistaken for a successful robot action.
- Shutdown now reports a failed simulator-stop acknowledgement without replacing the original task result with a second traceback. A warning still means stop could not be confirmed.
- The normal assistant path still uses the deterministic controller in `control.py`. No claim of learned autonomous pickup is made until a trained policy is connected and passes held-out evaluation.


## Learned-policy execution guardrails (2027-01-01)

- The PPO runner no longer drives the base with a hand-written staging trajectory before a focused reach/grasp/lift policy. If the target is outside that checkpoint's training region, execution stops without repositioning.
- Checkpoint observation and action dimensions are checked before motion. The supported deployment contract is 25 observations and 20 continuous actions.
- `place` training currently adds four goal/progress features (29 observations). Its checkpoint is rejected by deployment until the goal-aware observation is implemented and parity-tested. It must not fail later through an opaque model shape error.
- These checks do not make ROX autonomous or establish policy quality. A checkpoint still needs actual training, held-out evaluation, and a documented success rate before being called capable.

## Coordinate-frame contract

PPO training receives both the target and lower-effector positions in the chassis
coordinate frame. Camera perception returns target positions in world coordinates.
Before inference, the policy runner now asks the simulator to convert each
camera-derived target with the current chassis transform. The resulting local
target and the local effector position are then assembled into the 25-value
observation. Do not pass a world-space camera position directly to
`build_observation`.

The simulator exposes this conversion as the `world_to_chassis` request. Invalid
or non-finite positions are rejected. This keeps the training and deployment
observation frames aligned while allowing the chassis and upper module to move.

## Mechanical redesign constraint

The lower manipulator is intended to mount on the side of the capsule, immediately
above the storage opening, with its mounting base outside the storage volume and
its working envelope able to reach into the compartment. The upper capsule module
must rotate through a full 360-degree range relative to the wheeled chassis.
Preserve the existing `rox.tscn` source meshes and scene hierarchy while changing
the articulated physics reconstruction; validate joint clearance, camera view,
storage access, and collision behavior before treating the redesign as complete.

## Capsule rotation implementation

The articulated simulator now gives the capsule-to-chassis hinge an unrestricted
physical rotation instead of the previous +/-1.2 radian hinge limit. The command
interface still accepts a bounded orientation target in the range [-PI, PI], while
the hinge itself is not stopped at that range boundary. This provides access to
every heading without changing the source scene meshes. The side-mounted lower
arm remains a separate geometry-and-clearance change; it must be tested against
the storage opening before being considered complete.

## Lower-arm mounting update

The articulated reconstruction now mounts the lower arm to the capsule body at
`(-0.53, 0.70, -0.20)`, on the lower front-side edge above the storage opening.
Its yaw joint can turn through the full heading range so the arm can orient toward
the opening and work into the storage compartment. The existing lower-arm meshes
and camera pose are translated together at reconstruction time; `rox.tscn` is
not edited or replaced.

This is an initial kinematic placement, not a validated mechanical result. The
arm's swept volume, gripper access through the opening, camera visibility, joint
torque, and collisions still require live Godot simulation tests. Do not treat
storage insertion/retrieval as working until those tests pass.

### Mount-coordinate correction

The lower-arm mount target is defined in ROX-root coordinates and converted to
torso-local coordinates using the live torso transform before constructing its
yaw link. The visual assembly offset remains in ROX-root coordinates. This avoids
mixing a root-space mesh offset with a torso-local joint pivot.



### Lower-arm pivot coordinate contract

The lower-arm mount constant is in ROX-root coordinates. `make_arm()` creates its link rigid bodies and hinge nodes directly under the ROX root, so its `pivot` argument must remain in ROX-root coordinates even though the arm's parent rigid body is the torso. Converting the pivot to torso-local coordinates would shift the physical pivot because the generated bodies are not children of the torso. The preserved source meshes are translated by the same root-space offset. The Godot FK/IK integration test is the runtime check for this contract.

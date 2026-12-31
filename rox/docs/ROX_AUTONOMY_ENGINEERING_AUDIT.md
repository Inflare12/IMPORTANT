# ROX autonomy engineering audit

Audit basis: source on branch `work/rox-sourccey-integration`, commit
`9a017dc03b1ef8c160d5c8cbb853db1b77c9f8af`, plus the wheel-contact correction
and regression test committed immediately after it.

## Verified source-level findings

1. **Natural-language planning is not task autonomy.** `OllamaTaskPlanner`
   asks the model to emit one to six items from a fixed list of 20 movement
   primitives. The validator maps those names to a single normalized axis
   vector. Pickup, delivery, object search, and named-place navigation are
   explicitly rejected by the planner prompt.
2. **The current training robot has no gripper.** `Training/rox_model.gd`
   creates arm links and a `ToolHousing` mesh, but no finger joints, gripper
   actuator, contact sensors, or grasp state.
3. **The training target is not a physics object.** `Training/rox_training.gd`
   declares it as `MeshInstance3D`; there is no rigid-body contact, grasp,
   release, or payload dynamics to verify.
4. **The robot's arm is a kinematic visual hierarchy.** Joint commands update
   `Node3D` rotations directly. There are no per-link collision shapes or
   collision-aware motion constraints in this model.
5. **Base motion is direct transform editing.** `apply_control_action()`
   increments chassis position and yaw. The current training scene does not
   implement wheel dynamics, obstacle avoidance, localization, or path planning.
6. **The existing PPO policy is a reach-target policy.** Its 30-value
   observation is specific to a randomized target and three end-effectors. It
   is not a general scene-understanding or task policy.
7. **YOLO detections are 2D only.** The backend supplies image boxes and
   confidence. It does not produce metric depth or world coordinates. The
   spatial probe is simulator ground truth for one known training target and
   must not be described as camera perception.
8. **The head camera node is present but not selected by the current capture
   bridge.** The bridge captures the viewport's active camera; source presence
   alone does not prove that head-camera imagery is being used.
9. **A visible wheel/floor gap was present in the source geometry.** The
   training floor top is at y=-0.03 m and the wheel radius is 0.14 m. Wheel
   centers were at y=0.16 m, leaving a 0.05 m gap. Their centers are now set to
   y=0.11 m, which geometrically places the wheel bottoms at the floor top.

## Required architecture before claiming autonomous pickup

- Add a scene observation contract that returns stable object IDs, semantic
  labels, poses, dimensions, confidence/provenance, and timestamps. Keep
  simulator ground truth explicitly separate from image-derived perception.
- Implement an actual gripper with movable fingers, contact/collision
  detection, grasp constraints, release behavior, and payload state.
- Add arm kinematics, joint limits, collision checking, and a validated
  end-effector pose controller. A tool call should request a target pose, not
  bypass the controller with arbitrary actuator values.
- Add a task executor that repeatedly observes, chooses a capability/tool,
  executes a bounded action, checks postconditions, and replans or stops when
  observations disagree. It must not be a phrase-to-action lookup table.
- Add base localization and obstacle-aware navigation before implementing
  object approach or delivery.
- Train and evaluate policies against randomized objects, occlusions, poses,
  obstacles, and failure cases. Keep reach-policy metrics separate from
  manipulation and task-completion metrics.

## Verification gates

A source-level unit test is not a visual or physics test. Before merging
geometry changes, run Godot headless parse/startup and inspect the rendered
scene. Before enabling grasping, run deterministic simulator tests for
reachable/unreachable targets, collision rejection, grasp attachment, payload
retention while moving, release, and failed-grasp reporting. Before calling
vision operational, test the actual camera frame and detector on held-out
scenes and report false positives/negatives.

## Current claim boundary

The current branch supports a constrained language-to-motion layer, basic
kinematic arm/base movement, a reach-task PPO policy, optional 2D YOLO
detection, voice transcription, and TTS. It does **not** yet support autonomous
object pickup, carrying, navigation, delivery, or general task completion.
No such capability should be claimed until the corresponding simulator
mechanics and end-to-end tests exist.

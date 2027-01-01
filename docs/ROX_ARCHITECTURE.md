# ROX architecture

The Godot project is `rox/project.godot`. Its main scene is
`robotics_sim/world.tscn`. The original `Robot/rox.tscn` remains the source
of mesh geometry and camera mounting transforms. The runtime constructs
rigid bodies and joints from those assets. The torso has an open front
storage shell within the original envelope.

## Simulation

- Four hinged wheels drive the chassis through ground contact.
- The torso rotates on a constrained hinge. Each arm has yaw, shoulder,
  elbow, wrist and two sliding fingers. The finger forces act on rigid bodies.
- Hinge motors, joint limits, collision shapes and a per-step shape query
  constrain movement. Neighboring bodies have collision exceptions.
- The runtime command interface checks a short chassis path before translating.
  The coordinator can back away and turn a limited number of times when blocked.
- The lower arm carries its camera. Top and middle cameras follow the torso.
  Each camera has its own viewport, transform, field of view and update rate.
  Edit `camera_settings` on the world node to change these independently.
- The local simulation interface exposes joint feedback, end-effector poses,
  commands, inverse kinematics, stop, E-stop and rendered PNG observations.
  The root project contains the original ROX visual assets unchanged.

## Perception and control

`perception.py` detects the red block in RGB images using color segmentation
and connected components. It fits a known 16 cm cube to image bounds on a
calibrated resting plane. This assumes a level floor and a cube aligned with
the world axes. Occlusion, rotation and clipping reduce accuracy. The plane
estimate is unsuitable for locating a lifted object. Lift verification uses
image presence, gripper contact and a separate simulation height check.
Simulation ground truth is never supplied to the visual detector or planner.

The `scene` task also runs the existing ROX YOLO detector on all three camera
feeds using locally installed weights. It reports class labels, image bounds,
confidence and an approximate floor-contact position. These semantic results
are for inspection and do not authorize manipulation of unknown objects.

`control.py` coordinates visual approach, braking, pre-grasp, insertion,
gripper closure, incremental lifting and nearby floor placement. Multi-view
ray intersection provides a depth estimate when independent camera rays agree.
Commands pass through the existing
`RobotController` and `SafetySupervisor`. The Godot side checks limits again,
stops stale commands and latches E-stop. Software protections are intended
for simulation and do not establish readiness for physical hardware.

## Conversation

`assistant.py` uses the existing ROX AI router and memory store. The model
selects inspect, navigate, pick, place or a bounded sequence of these tasks. Each
step must succeed before the next starts. Unsupported
or malformed responses cannot issue motion. The optional VTuber provider uses
the upstream Open-LLM-VTuber OpenAI-compatible streaming client. The existing
ROX Vosk listener handles the default microphone. Piper and Windows audio
provide speech output.

## Learning

`training.tscn` uses the same world and robot scripts. Its agent implements
the interface consumed by the upstream Godot RL Agents Sync script, copied
unchanged under `robotics_sim/upstream` with its MIT license. The Python
trainer uses the upstream GodotEnv and Stable Baselines wrapper with PPO.
Each parallel environment is a separate Godot process with its own seed,
robot and block. Training observations include privileged simulator state.
Training commands use the robot directly. Runtime commands additionally pass
through the chassis path check, so the two control environments differ.
The optional policy runner obtains target coordinates from the RGB pipeline
and routes actions through the controller. This creates an observation
distribution difference that requires further evaluation.

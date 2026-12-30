# ROX Robotics Runtime — Sourccey-inspired integration

## Scope

This is an independent ROX implementation. It adopts general robotics workflow patterns—typed robot commands, operator/dead-man gating, calibration persistence, sensor freshness, demonstration capture and dataset audits—without importing Sourccey-specific CAD, joint maps, calibration values, motor IDs, firmware, or source files.

## Current integration boundary

ROX already has simulator adapters and a Godot JSON-line bridge. The robotics package in `rox/robotics/` adds transport-neutral contracts and safety gates. A simulator or hardware adapter must implement `CommandSink`; all teleoperation, replay and policy actions should pass through `RobotController`.

The current Godot scene does not yet expose a complete articulated Rox control API. Therefore this commit does not pretend that every joint, sensor or actuator is connected. Hardware output remains disabled until a separately reviewed adapter, real joint limits, calibration, emergency-stop circuit and tests exist.

## Modules

- `contracts.py`: joint limits and normalized command contract.
- `safety.py`: disarmed/armed/latched-E-stop states, explicit operator arming, dead-man requirement, finite-value checks, configured joint limits, bounded base commands and watchdog.
- `controller.py`: the single command gate for future teleoperation, replay and learned policies.
- `calibration.py`: versioned atomic calibration storage; loading never moves a motor.
- `telemetry.py`: thread-safe sensor snapshots; missing, failed and stale samples are unhealthy.
- `episodes.py`: local JSONL demonstrations with metadata and an audit function.

## Sourccey capability mapping

| Sourccey workflow | ROX direction |
| --- | --- |
| Host/client and SDK | Add a versioned ROX robot transport and SDK around the adapter boundary |
| Teleoperation | Operator input → dead-man gate → SafetySupervisor → RobotController |
| Calibration | ROX CalibrationStore plus per-joint calibration wizard and verification |
| Servo health | Read-only diagnostics adapter; never probe a port owned by an active controller |
| IMU, LiDAR, battery telemetry | TelemetryRegistry with explicit freshness and sensor-specific drivers |
| Record/replay | EpisodeRecorder first; replay must use RobotController and safety limits |
| Dataset audit/combine | Extend episode audits with schema, timing, camera/video decode and provenance checks |
| ACT / other policies | Optional LeRobot integration behind a feature extra; policy output remains safety-gated |
| Rollout | Short, supervised runs with operator stop and bounded duration |
| SLAM / navigation | Separate navigation adapter after sensor and base odometry contracts are validated |
| Audio / remote relay | Optional services; disabled by default and isolated from motion control |

## Licensing and provenance

- Godot Engine is MIT licensed; retain its copyright and licence notices.
- Sourccey MuJoCo simulator source declares MIT. Its README says its model includes the Sourccey URDF and 171 STL assets; the Sourccey hardware repository does not show a clear repository-level licence in the inspected root. Do not copy those model/CAD/URDF/STL assets into Rox without written permission or a clearly applicable licence.
- The separate `lerobot-robot-sourccey` plugin declares Apache-2.0. Reusing its code requires retaining the licence and notices, marking modified files, and respecting its patent/trademark clauses. This initial ROX package is independently written and does not vendor that plugin.
- LeRobot dependencies and model checkpoints have their own licences and terms. Audit each exact package, checkpoint, dataset, and asset before bundling or commercial distribution.
- No software licence guarantees freedom from every patent, trademark, privacy, product-safety or third-party IP claim. Obtain qualified legal review before commercial release.

## Validation gates before physical hardware

1. Define actual Rox joint names, units, hard stops, velocity/acceleration/torque limits and measured payload/centre-of-gravity envelope.
2. Implement and bench-test a hardware E-stop that cuts actuator power independently of this software.
3. Add sensor drivers with stale-data and disconnect tests.
4. Validate calibration against physical reference fixtures; never infer Sourccey calibration values for Rox.
5. Test command rejection, watchdog, E-stop latching, restart behavior and loss-of-communications.
6. Record and audit demonstrations in simulation; replay only in simulation until supervised hardware validation is complete.
7. Run all unit/integration tests on the target machine before enabling any actuator.

## Resource constraints

Keep the default install lightweight. Heavy training, video processing, MuJoCo, LeRobot, SLAM and model runtimes should be optional extras or separate environments. The local development laptop should run editor, tests and small CPU checks; large policy training belongs on a stronger machine or remote compute.

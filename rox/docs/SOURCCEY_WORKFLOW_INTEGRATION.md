# Sourccey-inspired workflow integration

ROX uses an independent implementation of general robotics workflow patterns.
It does not copy Sourccey's robot-specific motor maps, calibration values,
firmware, CAD, URDF, or source files.

## Workflow mapping

| Developer workflow | ROX implementation |
| --- | --- |
| Operator teleoperation | `RobotCommand` + `RobotController` + `ControlLeaseManager` |
| Dead-man / command lease | Single-owner, monotonic-time lease; expired leases cannot be renewed |
| Stop and watchdog | `RobotController` + `SafetySupervisor`; stop disarms and watchdog expiry latches E-stop |
| Sensor and camera health | `TelemetryRegistry`; missing, failed and stale readings are unhealthy |
| Demonstration capture | `EpisodeRecorder` JSONL episodes with metadata and audit |
| Calibration | `CalibrationStore`; explicit versioned calibration data, never applied on load |
| Simulator connection | Existing adapter boundary and Godot JSON-line bridge |
| Policy rollout | Must submit through the same controller and lease gate; no direct actuator path |

## Runtime sequence

1. Construct a simulator adapter and a `RobotController` with a configured
   `SafetySupervisor`.
2. Arm only after explicit operator confirmation.
3. Acquire a short control lease for the operator or policy session.
4. Refresh the lease while the dead-man control remains held.
5. Submit finite, bounded `RobotCommand` values through `RobotRuntime.command`.
6. Release the lease on key-up, focus loss, disconnect, or task completion.
7. Call `RobotRuntime.tick` continuously from the runtime loop.

A lease is not an emergency-stop circuit. Physical robots still require an
independent hardware E-stop, validated joint limits, calibrated sensors,
disconnect testing, and supervised bench testing. ROX now has a shared articulated model and control API in the main and training
scenes. The model is still kinematic: it is not a validated contact-physics,
actuator, payload, or hardware model. The training scene has a separate live
bridge validation; this does not imply physical readiness.

## Licensing and reuse boundary

The Sourccey LeRobot plugin declares Apache-2.0. ROX's workflow layer is
implemented independently and does not vendor that plugin. The Sourccey
hardware repository and simulation assets have separate provenance and
licensing; do not copy their CAD, meshes, URDF, firmware, motor IDs, or
calibration data into ROX without checking the exact file-level licence and
obtaining permission where needed.

Useful upstream references:
- [Sourccey LeRobot plugin](https://github.com/vulcan-forge/lerobot-robot-sourccey)
- [LeRobot](https://github.com/huggingface/lerobot)
- [Sourccey MuJoCo simulation](https://github.com/vulcan-forge/sourccey-simulation-mujoco)

## Sensor contracts added to ROX

The generic sensor boundary includes validated 2D LiDAR scans, IMU samples,
battery samples, and camera-frame status. These types intentionally contain no
device paths, GPIO assignments, motor identifiers, or model-specific
calibration. Concrete simulator or hardware adapters must publish samples to
`TelemetryRegistry`; stale or missing samples remain unhealthy.

The LiDAR helper can report the nearest valid return and a configurable
obstacle-threshold event. It is a measurement primitive, not a complete SLAM
or collision-avoidance system. Do not treat a single scan as a safety-rated
obstacle detector.

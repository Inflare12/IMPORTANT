# ROX

ROX is a **simulator-agnostic AI Robotics Engineer**: an engineering workspace that can inspect a robotics project, plan changes, execute controlled tools, interact with supported simulators, and verify real results.

The core loop is:

**OBSERVE → UNDERSTAND → PLAN → ACT → VERIFY → LEARN**

## What works today

- Shared Orchestrator for Overlay and Workspace.
- Permission-gated structured tools with bounded agent-plan execution.
- Safe project-relative filesystem access.
- Controlled terminal execution using argv lists with `shell=False`.
- Evidence-driven project verification through the repository pytest suite.
- Git status, diff, log, branch, checkout, snapshot and commit operations.
- Godot process discovery/lifecycle control plus simulator adapter architecture.
- Persistent project state, project memory, experiments and model/dataset registries.
- Provider-neutral LOXY routing with local OpenAI-compatible runtimes and cloud routing.
- Command palette shortcuts and a focused desktop engineering shell.
- CI for compilation and pytest plus a Windows packaging workflow.

ROX does **not** claim a simulator, provider, deployment target, or robotics capability is available when its real dependency is missing. Unsupported capabilities return explicit errors instead of fake success.

## Product shape

### ROX Overlay

A contextual command bar that can sit over the engineer's existing robotics workspace. It is hidden by default and can be toggled explicitly.

### ROX Workspace

A dedicated engineering environment for project files, LOXY, simulator controls, terminal output, verification, Git, experiments, models and training workflows.

Overlay and Workspace share the same core state and execution system.

## Architecture

```text
ROX Desktop
├── Overlay UI
├── Workspace UI
└── Project Context
       │
       ▼
ROX Core
├── Orchestrator
├── Agent Runtime
├── Project State
├── Memory
├── Permissions
├── Event Bus
├── Tool Registry
├── Terminal / Verification
└── Verification / Experiments
       │
       ▼
Adapters
├── Godot
├── Isaac
├── MuJoCo
├── Gazebo / ROS2
├── Webots
└── Future adapters / real robots
```

AI providers stay behind a provider/router boundary. LOXY is the reasoning brain; ROX owns the tools, permissions, project state, simulator integration and evidence.

## Godot robotics simulation

The separate `Training/` project contains the three-arm reach-task simulator. Its reset seed selects one of ten reproducible layouts: empty indoor, office, hospital corridor, classroom, warehouse, residential room, narrow corridor, obstacle-filled, dynamic-obstacle, and pickup/placement. The scene uses actual collision bodies; the dynamic profile moves a physics body during simulation.

The simulator's 2D LiDAR uses Godot physics raycasts and publishes cached physics-frame scans through the Python bridge. After resets it waits one physics callback for collision transforms to synchronize before publishing a fresh scan. Python fuses those scans into an occupancy grid and computes footprint-aware A* paths. `GodotReachEnv.navigate_to(...)` adds a bounded simulation-only closed-loop executor: it waits for fresh scan sequence numbers, replans through A*, sends base-only actions through the existing runtime command path, and stops on goal, stale sensor, missing safe path, repeated collision blocks, episode end, cancellation, or step limit. The simulator navigation path still uses simulator ground-truth pose. A separate experimental `ScanMatcherLocalizer` now performs bounded 2D correlative scan matching against an occupancy grid, initializes from odometry, and rejects weak scans. `ScanMatchingNavigationController` connects accepted pose estimates to A* and returns no navigation step when a scan is rejected. This stack is not yet wired into the Godot navigation loop and has no loop closure or robust global relocalization. Optional ROS 2 adapters convert `sensor_msgs/LaserScan` and common uncompressed `sensor_msgs/Image` encodings into validated, freshness-checked ROX sensor data, and expose a tightly bounded base-only `Twist` command sink behind the normal controller/safety layer. The ROS 2 adapter requires a ROS 2 installation and compatible robot driver; no arm hardware driver or certified physical safety system is included. The training grippers now require a physics-space shape intersection at the tool tip before a grasp is accepted; the target is still attached kinematically, so finger contact forces, friction and slip are not simulated.

Example commands from the `rox/` directory:

```powershell
python scripts/train_rox_reach.py --godot "C:\path\to\Godot_v4.6-stable_win64_console.exe" --envs 2 --steps 200000
python scripts/evaluate_rox_policy.py --godot "C:\path\to\Godot_v4.6-stable_win64_console.exe" --model ".rox\models\rox_reach_ppo.zip" --episodes 30
python scripts/rox_interactive.py --godot "C:\path\to\Godot_v4.6-stable_win64_console.exe" --model ".rox\models\rox_reach_ppo.zip" --voice --vosk-model ".rox\models\vosk-model-small-en-us-0.15"
```

Train the optional YOLO detector from an existing local checkpoint and local dataset YAML (no implicit checkpoint or dataset downloads):

```powershell
python -m pip install -e ".[vision]"
python scripts/train_rox_vision.py --weights ".rox\\models\\yolo-base.pt" --data "datasets\\rox-objects\\data.yaml" --output ".rox\\vision-runs" --epochs 100 --imgsz 640 --batch 8 --device cpu
```

The training script validates local train/validation paths and class names, removes dataset download hooks, trains from the supplied local weights, and validates the resulting best checkpoint. The Ultralytics AGPL-3.0 licensing caveat still applies.


Voice mode uses the configured wake word `rox` by default, applies VAD/confidence checks, and enables spoken replies. Use `--no-wake-word` only when direct microphone command acceptance is intended. Set `--voice-vad-threshold` and `--voice-confidence-threshold` to tune input gating for the microphone and room. The reusable multimodal layer validates detection geometry and confidence, preserves speech confidence, rejects low-confidence speech requests for clarification, and refuses stale/future camera frames for target resolution. Monocular 2D detections are not treated as metric depth or world coordinates.

Text and voice commands can request a simulator route with explicit coordinates, for example `ROX, navigate to x=1.0 z=-2.0`. ROX replans from fresh LiDAR scans and stops if no safe path is known, the sensor becomes stale, repeated collision checks block motion, or the bounded step limit is reached. Named destinations and real-world localization are not implemented.

See [docs/DEPENDENCY_LICENSES.md](docs/DEPENDENCY_LICENSES.md) before distributing model weights, datasets, voice assets, or a commercial build. The optional Ultralytics dependency is AGPL-3.0 and is not cleared for a proprietary commercial product without a suitable license.

## Development

```text
python -m pip install -e ".[dev]"
python -m rox.app
python -m pytest -q
```

The desktop application uses Python + PySide6. The runtime is intentionally biased toward measurable engineering actions rather than a chatbot-only experience.

See:

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- [docs/MVP.md](docs/MVP.md)
- [docs/AI.md](docs/AI.md)
- [docs/LOXY_RUNTIME.md](docs/LOXY_RUNTIME.md)

# ROX

ROX is a simulator-agnostic AI Robotics Engineer.

It is designed to work **with** the robotics workspace the engineer already uses rather than replacing it. ROX is being built around the loop:

**OBSERVE → UNDERSTAND → PLAN → ACT → VERIFY → LEARN**

## Current engineering foundation

The repository currently contains:

- a shared orchestrator for Overlay and Workspace;
- permission-gated structured tools;
- safe project-relative filesystem access;
- Godot process discovery and lifecycle control;
- persistent project state and separated memory storage;
- bounded agent-plan execution with cancellation and execution limits;
- deterministic verification from real measurements;
- append-oriented experiment records and metric comparison;
- a provider-neutral AI interface and task-based model router;
- CI for compilation and pytest;\n- controlled Git status/diff/log/branch/checkout/commit operations without arbitrary shell access.

The implementation is intentionally honest about unfinished integrations. For example, Godot metrics, project-bridge operations, cloud AI providers, billing, and physical-robot control are not claimed until their real dependencies and measurements exist.

## Product shape

### ROX Overlay

A transparent, always-on-top command bar intended to sit over the user's active robotics workspace. Consequential operations go through ROX's permission gate and explicit approval flow.

### ROX Workspace

A dedicated enclosed application for deeper planning, analysis, research, project management, experiment comparison, and longer-running agent tasks.

Overlay and Workspace share the same core state and execution system.

## Architecture

```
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

AI providers are deliberately behind a separate provider/router boundary so a provider cannot become the center of ROX's architecture.

## Development

The desktop prototype uses Python + PySide6. The first goal is one real, measurable robotics workflow rather than a collection of simulated features.

See:

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- [docs/MVP.md](docs/MVP.md)
- [docs/AI.md](docs/AI.md)

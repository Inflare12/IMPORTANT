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

## Development

```text
python -m pip install -e ".[dev]"
python -m rox.app
python -m pytest -q
```

### Learned-policy simulator mode

To prevent deterministic task scripts from being used for physical tasks, pass `--policy-dir` with trained PPO checkpoints:

```text
python -m rox.robotics_sim.assistant --execute --policy-dir path/to/checkpoints
```

The directory must contain `navigate.zip` for navigation and both `grasp.zip` and `lift.zip` for pickup. Each checkpoint must match the existing 25-value observation / 20-value action contract. Missing checkpoints fail closed. Placement has no learned deployment yet and is rejected in this mode; there is no scripted fallback. `cameras`, `inspect`, and `scene` remain observation-only operations. This mode is an integration path, not evidence that suitable trained checkpoints exist or have passed evaluation.

The desktop application uses Python + PySide6. The runtime is intentionally biased toward measurable engineering actions rather than a chatbot-only experience.

See:

- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- [docs/MVP.md](docs/MVP.md)
- [docs/AI.md](docs/AI.md)
- [docs/LOXY_RUNTIME.md](docs/LOXY_RUNTIME.md)

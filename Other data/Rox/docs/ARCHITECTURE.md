# ROX Architecture

## Core principle

ROX is not a simulator. It is the agent layer above the simulator or robotics tool the user already uses.

The same project context must be available from both user-facing modes:

- **Overlay mode:** visible execution over the user's open workspace.
- **Workspace mode:** enclosed planning, analysis, research, and management.

Neither UI should contain robotics logic. Both send intents to the same orchestrator.

## First implementation

The first implementation uses Python + PySide6 because:

1. robotics tooling is heavily Python-oriented;
2. it keeps the prototype lightweight on development machines;
3. a native desktop window can provide the always-on-top overlay;
4. we can later replace the shell without rewriting the core agent contracts.

## Planned layers

```
Desktop shell
    ↓
Presentation
    ├── Overlay
    └── Workspace
    ↓
Orchestrator
    ├── Project state
    ├── Memory
    ├── Permissions
    ├── Tool registry
    └── Agent runtime
    ↓
Adapters
    ├── Godot
    ├── Isaac
    ├── MuJoCo
    ├── Gazebo
    ├── Webots
    └── Real robot
```

## Important execution rule

The overlay does not directly mutate a project.

A command follows:

`intent → plan → permission check → tool call → observation → verification → result`

This is critical for trustworthy robotics automation.

## Adapter contract

Every simulator adapter should expose the same conceptual operations:

- connect()
- disconnect()
- inspect()
- reset()
- start()
- stop()
- step()
- observe()
- metrics()
- run_experiment()

The adapter translates those operations into the simulator's native API/CLI.

## Future agent loop

```
OBSERVE
  ↓
FIND FAILURE
  ↓
FORM HYPOTHESIS
  ↓
DESIGN EXPERIMENT
  ↓
USER APPROVAL
  ↓
MODIFY
  ↓
RUN
  ↓
MEASURE
  ↓
COMPARE
  ↓
CONCLUDE
  ↓
NEXT EXPERIMENT
```

# ROX Product Model

## One system, two surfaces

ROX has one agent runtime and two ways to interact with it.

### 1. Live Overlay

The transparent floating bar belongs to the user's current workspace.

The user can say:

> Make the robot arm rotate 360 degrees around the central base.

ROX should understand the connected project, plan the change, execute through the appropriate adapter/tools, verify the result, and report what happened without taking the user out of the simulator.

### 2. Enclosed Workspace

The user can instead ask:

> Why did experiment 18 perform worse than experiment 17?

ROX can inspect project state, experiment history, logs, metrics, and research context in the dedicated workspace.

## Shared state

These surfaces are not separate assistants.

They share:

- project identity
- connected adapter
- agent state
- tool permissions
- experiment records
- verification results
- research/memory

Switching surfaces must never reset the agent's understanding of the project.

## Safety model

ROX actions are classified before execution:

- read-only inspection
- project modification
- execution / training / deployment

Higher-impact actions require explicit permission. The visible overlay is not permission to silently perform arbitrary destructive actions.

# ROX MVP

The MVP is not "support every simulator."

It is one complete vertical loop that proves the abstraction.

## Vertical slice

1. Open a robotics project.
2. ROX identifies the project root.
3. User opens the ROX overlay over the simulator/editor.
4. User says what they want changed.
5. ROX plans the operation.
6. ROX uses a workspace adapter/tool instead of blindly editing files.
7. The simulator runs.
8. ROX observes the result.
9. ROX verifies the requested condition.
10. ROX reports the result in the overlay.
11. The same state is visible in the enclosed ROX Workspace.

## First real adapter

Godot is the first adapter target because it gives us a practical way to validate the full interaction without needing proprietary robotics hardware.

This does **not** make ROX a Godot product. Godot is simply adapter #1.

## After the first loop

Add adapters one at a time:

- MuJoCo
- Gazebo / ROS 2
- Isaac
- Webots
- other simulators
- real robot interfaces

The common ROX project/experiment model should not change when a new adapter is added.

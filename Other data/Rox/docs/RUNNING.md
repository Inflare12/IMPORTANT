# Running ROX

## Windows

From a checked-out ROX repository:

```powershell
py -3.10 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[dev]"
pytest -q
python -m rox.app
```

Run ROX from the root of the robotics project you want it to understand.

For the first test, use a Godot project root:

```powershell
cd E:\path\to\your\godot-project
rox
```

If that directory contains `project.godot`, ROX detects the Godot adapter.

## What works in this first build

- transparent always-on-top overlay
- enclosed ROX workspace
- shared orchestrator between both surfaces
- project discovery
- basic project inspection
- Godot project detection
- simulator adapter contract
- permission model foundation
- event model foundation
- tests for the core

## What is deliberately not implemented yet

The agent does not silently edit or execute arbitrary project commands.

The next vertical slice adds:

1. explicit user-approved project modification tools;
2. Godot launch/control;
3. live observation;
4. a real command → plan → execute → verify loop;
5. persistent experiment records.

That sequence is intentional: we prove that ROX can safely operate a real robotics project before adding an LLM layer.

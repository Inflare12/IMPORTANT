from __future__ import annotations

import os
from pathlib import Path

from rox.adapters.process import ProcessSimulatorAdapter

class IsaacAdapter(ProcessSimulatorAdapter):
    name = "isaac"

    def __init__(self, project_root: Path):
        super().__init__(project_root, os.environ.get("ROX_ISAAC_BIN"), [])

class MuJoCoAdapter(ProcessSimulatorAdapter):
    name = "mujoco"

    def __init__(self, project_root: Path):
        super().__init__(project_root, os.environ.get("ROX_MUJOCO_BIN"), [])

class GazeboAdapter(ProcessSimulatorAdapter):
    name = "gazebo"

    def __init__(self, project_root: Path):
        super().__init__(project_root, os.environ.get("ROX_GAZEBO_BIN", "gz"), ["sim"])

class WebotsAdapter(ProcessSimulatorAdapter):
    name = "webots"

    def __init__(self, project_root: Path):
        super().__init__(project_root, os.environ.get("ROX_WEBOTS_BIN"), [])

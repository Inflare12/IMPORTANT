import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from rox.core.orchestrator import Orchestrator
from rox.ui.overlay import OverlayBar
from rox.ui.workspace_v2 import ROXWorkspaceV2


def test_workspace_v2_builds_command_center(tmp_path: Path):
    app = QApplication.instance() or QApplication([])
    orchestrator = Orchestrator(tmp_path)
    overlay = OverlayBar(orchestrator)
    workspace = ROXWorkspaceV2(orchestrator, overlay)

    assert workspace.windowTitle().startswith("ROX")
    assert workspace._bottom_dock is not None
    assert workspace._bottom_dock.isVisible() is False
    assert workspace._model_selector is not None
    assert workspace._model_selector.count() >= 5
    assert workspace._command_palette is not None

    workspace._show_output("Events", ["ready"])
    assert workspace._bottom_dock.isVisible()
    assert workspace._output_list.count() == 1

    workspace.close()
    overlay.close()
    app.processEvents()

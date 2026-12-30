import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from rox.core.orchestrator import Orchestrator
from rox.ui.hardened_workspace import HardenedWorkspaceWindow, LoxyRequestWorker
from rox.ui.overlay import OverlayBar


def test_hardened_workspace_constructs_with_screen_safe_geometry():
    app = QApplication.instance() or QApplication([])
    orchestrator = Orchestrator(Path.cwd())
    overlay = OverlayBar(orchestrator)
    workspace = HardenedWorkspaceWindow(orchestrator, overlay)

    assert workspace.windowTitle() == "ROX"
    assert workspace.minimumWidth() <= workspace.width()
    assert workspace.minimumHeight() <= workspace.height()
    assert workspace.overlay.isVisible() is False

    workspace.close()
    overlay.close()
    app.processEvents()


def test_loxy_worker_reports_result_without_running_on_ui_thread():
    class FakeOrchestrator:
        def handle(self, text):
            return {"echo": text}

    worker = LoxyRequestWorker(FakeOrchestrator(), "hello")
    results = []
    errors = []
    worker.result.connect(results.append)
    worker.error.connect(errors.append)

    worker.run()

    assert results == [{"echo": "hello"}]
    assert errors == []

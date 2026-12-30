import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication

from rox.core.orchestrator import Orchestrator
from rox.ui.hardened_workspace import HardenedWorkspaceWindow, LoxyRequestWorker
from rox.ui.overlay import OverlayBar


def _workspace(tmp_path: Path):
    app = QApplication.instance() or QApplication([])
    orchestrator = Orchestrator(tmp_path)
    overlay = OverlayBar(orchestrator)
    workspace = HardenedWorkspaceWindow(orchestrator, overlay)
    return app, workspace, overlay


def test_hardened_workspace_constructs_with_screen_safe_geometry(tmp_path):
    app, workspace, overlay = _workspace(tmp_path)

    assert workspace.windowTitle() == "ROX"
    assert workspace.minimumWidth() <= workspace.width()
    assert workspace.minimumHeight() <= workspace.height()
    assert workspace.overlay.isVisible() is False

    workspace.close()
    overlay.close()
    app.processEvents()


def test_system_tabs_are_real_and_navigable(tmp_path):
    app, workspace, overlay = _workspace(tmp_path)

    for name in ("Training", "Models", "Memory", "Experiments", "Settings"):
        assert name in workspace._system_tabs
        workspace.show_center_tab(name)
        assert workspace.center_stack.currentIndex() == workspace._system_tabs[name]
        assert workspace._tab_widgets[name].isChecked()

    workspace.show_center_tab("Settings")
    assert workspace.settings_scale.currentText() in {"90%", "100%", "110%"}
    assert workspace.settings_overlay.isChecked() is False

    workspace.close()
    overlay.close()
    app.processEvents()


def test_workspace_health_check_produces_evidence(tmp_path):
    app, workspace, overlay = _workspace(tmp_path)

    workspace._run_workspace_health()

    text = workspace.verification_output.toPlainText()
    assert "ROX workspace health" in text
    assert "Project inspection" in text
    assert "LOXY provider" in text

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

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from rox.core.orchestrator import Orchestrator
from rox.ui.overlay import OverlayBar
from rox.ui.modern_workspace import ModernWorkspaceWindow, PromptEditor


def test_ui_smoke():
    app = QApplication.instance() or QApplication([])
    orchestrator = Orchestrator(Path.cwd())
    overlay = OverlayBar(orchestrator)
    workspace = ModernWorkspaceWindow(orchestrator, overlay)

    assert workspace.windowTitle() == "ROX"
    assert workspace.overlay_button is not None
    assert workspace.prompt is not None
    assert workspace.scale_combo is not None
    assert workspace.scale_combo.currentText() in {"90%", "100%", "110%"}

    overlay.close()
    workspace.close()
    app.processEvents()


def test_prompt_editor_enter_sends_and_shift_enter_adds_newline():
    app = QApplication.instance() or QApplication([])
    prompt = PromptEditor()
    sent = []
    prompt.send_requested.connect(lambda: sent.append(True))
    prompt.show()
    prompt.setFocus()

    QTest.keyClicks(prompt, "hello")
    QTest.keyClick(prompt, Qt.Key.Key_Return)
    assert sent == [True]
    assert prompt.toPlainText() == "hello"

    prompt.clear()
    QTest.keyClicks(prompt, "line 1")
    QTest.keyClick(prompt, Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier)
    QTest.keyClicks(prompt, "line 2")
    assert sent == [True]
    assert prompt.toPlainText() == "line 1\nline 2"

    prompt.close()
    app.processEvents()

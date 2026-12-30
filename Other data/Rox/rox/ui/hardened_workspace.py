from __future__ import annotations

import html
import os
from pathlib import Path

from PySide6.QtCore import QThread, QObject, Signal, Slot
from PySide6.QtWidgets import QFileDialog, QPushButton, QApplication

from rox.ui.modern_workspace import ModernWorkspaceWindow


class LoxyRequestWorker(QObject):
    result = Signal(object)
    error = Signal(str)
    finished = Signal()

    def __init__(self, orchestrator, text: str) -> None:
        super().__init__()
        self.orchestrator = orchestrator
        self.text = text

    @Slot()
    def run(self) -> None:
        try:
            self.result.emit(self.orchestrator.handle(self.text))
        except Exception as exc:
            self.error.emit(str(exc))
        finally:
            self.finished.emit()


class HardenedWorkspaceWindow(ModernWorkspaceWindow):
    """Production hardening layer for the existing ROX workspace UI.

    Keeps the existing workspace intact while fixing blocking UI operations,
    project-folder selection, and screen-size geometry without duplicating the
    full UI implementation.
    """

    def __init__(self, *args, **kwargs):
        self._request_thread: QThread | None = None
        self._request_worker: LoxyRequestWorker | None = None
        super().__init__(*args, **kwargs)

    def _apply_scale(self, scale: float, persist: bool = True) -> None:
        self._ui_scale = float(scale)
        if persist:
            self._settings.setValue("ui/scale", self._ui_scale)

        app = QApplication.instance()
        if app is not None:
            from PySide6.QtGui import QFont

            font = QFont("Segoe UI")
            font.setPointSize(max(8, round(9.5 * self._ui_scale)))
            app.setFont(font)

        self.setStyleSheet(self._stylesheet())

        requested_width = self._px(self._BASE_WIDTH)
        requested_height = self._px(self._BASE_HEIGHT)
        minimum_width = self._px(self._BASE_MIN_WIDTH)
        minimum_height = self._px(self._BASE_MIN_HEIGHT)

        screen = app.primaryScreen() if app is not None else None
        available = screen.availableGeometry() if screen is not None else None
        if available is not None:
            safe_width = max(800, available.width() - 32)
            safe_height = max(600, available.height() - 64)
            requested_width = min(requested_width, safe_width)
            requested_height = min(requested_height, safe_height)
            minimum_width = min(minimum_width, requested_width)
            minimum_height = min(minimum_height, requested_height)

        self.setMinimumSize(minimum_width, minimum_height)
        self.resize(requested_width, requested_height)

        if hasattr(self, "rail"):
            self.rail.setFixedWidth(self._px(52))
        if hasattr(self, "explorer"):
            self.explorer.setFixedWidth(self._px(245))
        if hasattr(self, "copilot"):
            self.copilot.setFixedWidth(self._px(360))
        if hasattr(self, "prompt"):
            self.prompt.setFixedHeight(self._px(100))
        if hasattr(self, "scale_combo"):
            self.scale_combo.blockSignals(True)
            self.scale_combo.setCurrentText(f"{round(self._ui_scale * 100)}%")
            self.scale_combo.blockSignals(False)

    def send_prompt(self) -> None:
        if self._request_thread is not None:
            return

        text = self.prompt.toPlainText().strip()
        if not text:
            return

        self.prompt.clear()
        self._append_chat("You", text)
        self._set_status("LOXY is working…")
        self.prompt.setEnabled(False)

        for button in self.findChildren(QPushButton):
            if button.text() == "Send":
                button.setEnabled(False)
                break

        thread = QThread(self)
        worker = LoxyRequestWorker(self.orchestrator, text)
        worker.moveToThread(thread)

        self._request_thread = thread
        self._request_worker = worker

        thread.started.connect(worker.run)
        worker.result.connect(self._handle_prompt_result)
        worker.error.connect(self._handle_prompt_error)
        worker.finished.connect(thread.quit)
        thread.finished.connect(worker.deleteLater)
        thread.finished.connect(self._prompt_worker_finished)
        thread.start()

    @Slot(object)
    def _handle_prompt_result(self, result: object) -> None:
        rendered = self._render_result(result)
        self._append_chat("LOXY", rendered)
        self.overview_output.setHtml(rendered)
        self._set_status("LOXY completed")

    @Slot(str)
    def _handle_prompt_error(self, message: str) -> None:
        self._append_chat(
            "ROX",
            f"<span style='color:#f87171'>{html.escape(message)}</span>",
        )
        self._set_status("LOXY request failed", error=True)

    @Slot()
    def _prompt_worker_finished(self) -> None:
        thread = self._request_thread
        self._request_thread = None
        self._request_worker = None

        self.prompt.setEnabled(True)
        for button in self.findChildren(QPushButton):
            if button.text() == "Send":
                button.setEnabled(True)
                break
        self.prompt.setFocus()

        if thread is not None:
            thread.deleteLater()

    def _open_project(self) -> None:
        current = Path(self.orchestrator.project.root)
        selected = QFileDialog.getExistingDirectory(
            self,
            "Open ROX Project Folder",
            str(current if current.exists() else Path.home()),
            QFileDialog.Option.ShowDirsOnly | QFileDialog.Option.DontResolveSymlinks,
        )
        if not selected:
            return

        selected_path = Path(selected).resolve()
        self.orchestrator = type(self.orchestrator)(project_root=selected_path)
        self.overlay.orchestrator = self.orchestrator
        self.project_name.setText(selected_path.name or str(selected_path))
        self._active_file = ""
        self._file_original = ""
        self.editor.clear()
        self.editor_title.setText("No file selected")
        self.save_button.setEnabled(False)
        self._refresh_all()
        self._set_status(f"Project opened: {selected_path.name or selected_path}")


__all__ = ["HardenedWorkspaceWindow", "LoxyRequestWorker"]

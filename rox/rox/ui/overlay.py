from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QTextEdit, QVBoxLayout

from rox.core.orchestrator import Orchestrator
from rox.ui.theme import ACCENT, MUTED, TEXT, pill_style, card_style
from rox.ui.command_runner import CommandRunner


class OverlayBar(QFrame):
    """Optional compact ROX command palette.

    The workspace is the primary UI. This window is deliberately hidden at
    startup and can be toggled from the workspace or Ctrl+Space.
    """

    result_ready = Signal(str)

    def __init__(self, orchestrator: Orchestrator):
        super().__init__()
        self.orchestrator = orchestrator
        self.runner = CommandRunner()
        self.runner.finished.connect(self._command_finished)
        self.runner.failed.connect(self._command_failed)
        self.setWindowTitle("ROX — Quick Assistant")
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setMinimumWidth(720)
        self.setMaximumWidth(980)
        self.resize(780, 250)
        self.setStyleSheet(card_style())

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        top = QHBoxLayout()
        brand = QLabel("ROX")
        brand.setStyleSheet(f"font-size:16px;font-weight:900;color:{ACCENT};")
        top.addWidget(brand)

        self.status = QLabel(self._status_text())
        self.status.setStyleSheet(pill_style())
        top.addWidget(self.status)
        top.addStretch()

        close = QPushButton("Hide")
        close.setToolTip("Hide the ROX overlay. The workspace remains open.")
        close.clicked.connect(self.hide)
        top.addWidget(close)
        root.addLayout(top)

        row = QHBoxLayout()
        self.input = QLineEdit()
        self.input.setPlaceholderText("Ask LOXY to explain, inspect, plan, verify, or act…")
        self.input.setClearButtonEnabled(True)
        self.input.returnPressed.connect(self.run_command)
        row.addWidget(self.input, 1)

        self.button = QPushButton("Run")
        self.button.setMinimumWidth(90)
        self.button.clicked.connect(self.run_command)
        row.addWidget(self.button)
        root.addLayout(row)

        self.output = QTextEdit()
        self.output.setReadOnly(True)
        self.output.setPlaceholderText("LOXY responses appear here.")
        self.output.setMaximumHeight(125)
        root.addWidget(self.output)

        QShortcut(QKeySequence("Ctrl+Space"), self).activated.connect(self.focus_input)
        self.move_to_top_center()

    def _status_text(self) -> str:
        adapter = self.orchestrator.adapter
        cloud = getattr(self.orchestrator, "cloud_loxy", None)
        ai = "LOXY online" if cloud is not None and cloud.configured else "LOXY offline"
        model = getattr(cloud, "deployment_name", "") if cloud is not None else ""
        suffix = f" • {model}" if model else ""
        adapter_name = adapter.name if adapter else "no simulator"
        return f"{ai}{suffix} • {adapter_name}"

    def move_to_top_center(self):
        screen = self.screen().availableGeometry() if self.screen() else None
        if screen:
            self.move(
                screen.x() + (screen.width() - self.width()) // 2,
                screen.y() + 28,
            )

    def showEvent(self, event):
        super().showEvent(event)
        self.move_to_top_center()

    def focus_input(self):
        self.show()
        self.raise_()
        self.activateWindow()
        self.input.setFocus()

    def _set_busy(self, busy: bool, label: str | None = None):
        self.input.setEnabled(not busy)
        self.button.setEnabled(not busy)
        if label:
            self.status.setText(label)

    def run_command(self):
        text = self.input.text().strip()
        if not text:
            self.focus_input()
            return
        self._pending_text = text
        self._set_busy(True, "Working…")
        self.runner.run(self.orchestrator.handle, text)

    def _command_finished(self, result):
        result = str(result or "")
        if result.startswith("Approval required"):
            choice = QMessageBox.question(
                self,
                "ROX approval required",
                result + "\n\nAllow this operation?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if choice == QMessageBox.StandardButton.Yes:
                self._set_busy(True, "Executing…")
                self.runner.run(self.orchestrator.approve, self._pending_text)
                return
            result = "Cancelled by user."

        self.output.setPlainText(result)
        self._set_busy(False, "Ready")
        self.input.clear()
        self.input.setFocus()
        self.result_ready.emit(result)

    def _command_failed(self, error: str):
        self._set_busy(False, "ROX error")
        self.output.setPlainText(error)
        self.result_ready.emit(f"ROX error: {error}")
        self.input.setFocus()

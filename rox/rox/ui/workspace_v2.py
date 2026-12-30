from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QComboBox, QDockWidget, QFrame, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QPushButton, QVBoxLayout, QWidget,
)

from rox.ai.cloud import CloudLoxyClient
from rox.ai.local_loxy import LocalLoxyClient
from rox.ui.hardened_workspace import HardenedWorkspaceWindow


class ROXWorkspaceV2(HardenedWorkspaceWindow):
    """Focused engineering shell over the real ROX runtime systems."""

    def __init__(self, *args, **kwargs):
        self._command_palette: QWidget | None = None
        self._bottom_dock: QDockWidget | None = None
        self._model_selector: QComboBox | None = None
        super().__init__(*args, **kwargs)
        self._install_v2_shell()

    def _install_v2_shell(self) -> None:
        self.setWindowTitle("ROX — Robotics Engineering Workspace")
        self.setDockNestingEnabled(True)
        self._install_model_selector()
        self._install_bottom_dock()
        self._install_command_palette()
        self._restyle_v2()

    def _restyle_v2(self) -> None:
        self.setStyleSheet(self.styleSheet() + """
        QMainWindow { background:#08090c; }
        QFrame#rail { background:#0a0b0f; border-right:1px solid #191c24; border-radius:0; }
        QFrame#explorer { background:#0d0f14; border:0; border-right:1px solid #1b1e27; border-radius:0; }
        QFrame#copilot { background:#0d0f14; border:0; border-left:1px solid #1b1e27; border-radius:0; }
        QFrame#topbar { background:#0c0e13; border:0; border-bottom:1px solid #1b1e27; border-radius:0; }
        QFrame#editor { background:#08090c; border:0; border-radius:0; }
        QPushButton { border:0; background:transparent; color:#a1a1aa; }
        QPushButton:hover { background:#181b23; color:#f4f4f5; }
        QPushButton#primary { background:#7c5cff; color:white; }
        QLineEdit, QPlainTextEdit { border:1px solid #242833; background:#0a0c11; }
        QComboBox { border:1px solid #252a35; background:#11141a; }
        QDockWidget { background:#0b0d12; color:#a1a1aa; titlebar-close-icon:none; }
        QDockWidget::title { background:#0b0d12; border-top:1px solid #1b1e27; padding:6px 10px; }
        """)

    def _install_model_selector(self) -> None:
        if not hasattr(self, "runtime_pill"):
            return
        parent = self.runtime_pill.parentWidget()
        layout = parent.layout() if parent else None
        if layout is None:
            return
        self._model_selector = QComboBox()
        self._model_selector.setToolTip("Select the configured LOXY provider/model")
        self._model_selector.addItems([
            "Auto",
            "Local · qwen3:0.6b",
            "GPT · openai/gpt-5.6-sol",
            "Claude · anthropic/claude-sonnet-5",
            "Claude · anthropic/claude-opus-5",
            "Gemini · google/gemini-3.1-pro-preview",
            "Custom / Gateway model…",
        ])
        current = getattr(getattr(self.orchestrator, "cloud_loxy", None), "model", "")
        for i in range(self._model_selector.count()):
            if current and current in self._model_selector.itemText(i):
                self._model_selector.setCurrentIndex(i)
                break
        self._model_selector.currentTextChanged.connect(self._model_changed)
        layout.insertWidget(max(0, layout.count() - 2), self._model_selector)

    def _model_changed(self, value: str) -> None:
        if value == "Auto":
            self._set_status("LOXY routing: Auto")
            return
        if value.startswith("Local"):
            self.orchestrator.cloud_loxy = LocalLoxyClient()
            self._set_status(f"LOXY local: {self.orchestrator.cloud_loxy.model}")
            return
        model = value.split("·", 1)[-1].strip()
        if not model or "Custom" in value:
            self._set_status("Use AI Control for a custom/gateway model")
            return
        cloud = self.orchestrator.cloud_loxy
        if not isinstance(cloud, CloudLoxyClient):
            cloud = CloudLoxyClient()
            self.orchestrator.cloud_loxy = cloud
        try:
            cloud.set_model(model)
            self._set_status(f"LOXY model: {model}")
        except Exception as exc:
            self._set_status(str(exc), error=True)

    def _install_bottom_dock(self) -> None:
        dock = QDockWidget("OUTPUT", self)
        dock.setAllowedAreas(Qt.DockWidgetArea.BottomDockWidgetArea)
        dock.setFeatures(QDockWidget.DockWidgetFeature.DockWidgetClosable | QDockWidget.DockWidgetFeature.DockWidgetMovable)
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(10, 6, 10, 8)
        head = QHBoxLayout()
        title = QLabel("OUTPUT")
        title.setStyleSheet("font-weight:800;color:#e4e4e7;")
        head.addWidget(title)
        head.addStretch()
        for name, callback in (("Problems", self._show_problems), ("Events", self._show_events), ("Terminal", self._show_terminal)):
            button = QPushButton(name)
            button.clicked.connect(callback)
            head.addWidget(button)
        layout.addLayout(head)
        self._output_list = QListWidget()
        self._output_list.setMaximumHeight(120)
        layout.addWidget(self._output_list)
        dock.setWidget(panel)
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, dock)
        dock.hide()
        self._bottom_dock = dock

    def _show_output(self, title: str, lines: list[str]) -> None:
        if self._bottom_dock is None:
            return
        self._output_list.clear()
        self._output_list.addItems(lines or ["No output available."])
        self._bottom_dock.setWindowTitle(title.upper())
        # A QDockWidget cannot report itself visible while its QMainWindow parent
        # is hidden. The output command is user-facing, so make the workspace
        # visible when invoked programmatically from a cold/hidden workspace too.
        if not self.isVisible():
            self.show()
        self._bottom_dock.show()
        self._bottom_dock.raise_()
        self._bottom_dock.setFocus()

    def _show_problems(self) -> None:
        text = self.verification_output.toPlainText().strip()
        self._show_output("Problems", [line for line in text.splitlines() if "FAIL" in line] or ["No current verification failures."])

    def _show_events(self) -> None:
        events = getattr(self.orchestrator, "events", [])
        lines = [f"{event.kind}" for event in events[-30:]] if events else []
        self._show_output("Events", lines or ["No events recorded yet."])

    def _show_terminal(self) -> None:
        self._show_output("Terminal", [
            "Controlled terminal is available through terminal.run.",
            "Commands use argv execution with shell parsing disabled.",
        ])

    def _install_command_palette(self) -> None:
        for sequence in ("Ctrl+K", "Ctrl+Shift+P"):
            shortcut = QShortcut(QKeySequence(sequence), self)
            shortcut.activated.connect(self._toggle_command_palette)
        self._command_palette = QWidget(self)
        self._command_palette.setWindowFlags(Qt.WindowType.Tool | Qt.WindowType.FramelessWindowHint)
        self._command_palette.setStyleSheet("background:#101218;border:1px solid #343946;border-radius:10px;")
        layout = QVBoxLayout(self._command_palette)
        layout.setContentsMargins(10, 10, 10, 10)
        field = QLineEdit()
        field.setPlaceholderText("Search commands…")
        layout.addWidget(field)
        commands = [
            ("Open project", self._open_project),
            ("Refresh workspace", self._refresh_all),
            ("Run health check", self._run_workspace_health),
            ("Run project verification", self._run_project_verification),
            ("Open simulator", lambda: self.show_center_tab("Simulator")),
            ("Open Git", lambda: self.show_center_tab("Git")),
            ("Open verification", lambda: self.show_center_tab("Verification")),
            ("Open settings", lambda: self.show_center_tab("Settings")),
            ("Toggle sidebar", self.toggle_sidebar),
            ("Toggle copilot", self.toggle_copilot),
            ("Toggle overlay", self.toggle_overlay),
        ]
        self._palette_buttons: list[tuple[str, QPushButton]] = []
        for name, callback in commands:
            button = QPushButton(name)
            button.setStyleSheet("text-align:left;padding:8px 10px;")
            button.clicked.connect(lambda checked=False, cb=callback: self._run_palette(cb))
            layout.addWidget(button)
            self._palette_buttons.append((name.lower(), button))
        field.textChanged.connect(self._filter_palette)
        self._palette_field = field
        self._command_palette.adjustSize()

    def _run_project_verification(self) -> None:
        try:
            result = self.orchestrator._run_registered_tool("verification.project", {})
            status = str(result.get("status", "UNKNOWN")) if isinstance(result, dict) else str(result)
            self._show_output("Verification", [status, str(result.get("stdout", ""))[-4000:] if isinstance(result, dict) else str(result)])
            self._set_status(f"Project verification: {status}", error=status == "FAIL")
        except Exception as exc:
            self._set_status(f"Verification failed to start: {exc}", error=True)

    def _filter_palette(self, text: str) -> None:
        query = text.strip().lower()
        for name, button in self._palette_buttons:
            button.setVisible(not query or query in name)

    def _run_palette(self, callback) -> None:
        if self._command_palette:
            self._command_palette.hide()
        callback()

    def _toggle_command_palette(self) -> None:
        if self._command_palette is None:
            return
        if self._command_palette.isVisible():
            self._command_palette.hide()
            return
        self._palette_field.clear()
        self._command_palette.adjustSize()
        center = self.geometry().center()
        pos = self.mapToGlobal(center)
        self._command_palette.move(pos.x() - self._command_palette.width() // 2, pos.y() - 180)
        self._command_palette.show()
        self._palette_field.setFocus()


__all__ = ["ROXWorkspaceV2"]

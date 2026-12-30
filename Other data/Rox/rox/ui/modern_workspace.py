from __future__ import annotations

import html
import os
from pathlib import Path

from PySide6.QtCore import QSettings, QTimer, Qt, Signal
from PySide6.QtGui import QAction, QFont, QKeyEvent, QKeySequence
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QStackedWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from rox.core.orchestrator import Orchestrator
from rox.ui.overlay import OverlayBar
from rox.ui.theme import DANGER, MUTED, SUCCESS, TEXT

BG = "#09090b"
PANEL = "#0f1014"
PANEL_2 = "#13151b"
BORDER = "#272a33"
BORDER_2 = "#1c1f27"
VIOLET = "#8b7cff"
CYAN = "#22d3ee"
WHITE = "#f4f4f5"


class PromptEditor(QPlainTextEdit):
    """Chat composer: Enter sends; Shift+Enter inserts a newline."""

    send_requested = Signal()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                super().keyPressEvent(event)
            else:
                self.send_requested.emit()
            return
        super().keyPressEvent(event)


class ModernWorkspaceWindow(QMainWindow):
    """ROX's production developer workspace."""

    _BASE_WIDTH = 1500
    _BASE_HEIGHT = 940
    _BASE_MIN_WIDTH = 1180
    _BASE_MIN_HEIGHT = 720

    def __init__(self, orchestrator: Orchestrator, overlay: OverlayBar):
        super().__init__()
        self.orchestrator = orchestrator
        self.overlay = overlay
        self._active_file = ""
        self._file_original = ""
        self._sidebar_collapsed = False
        self._right_collapsed = False
        self._tab_widgets: dict[str, QPushButton] = {}
        self._settings = QSettings("ROX", "ROX")
        self._ui_scale = float(self._settings.value("ui/scale", 1.0))
        if self._ui_scale not in {0.9, 1.0, 1.1}:
            self._ui_scale = 1.0

        self.setWindowTitle("ROX")
        self._apply_scale(self._ui_scale, persist=False)
        self._build_shortcuts()
        self._build_ui()
        self._refresh_all()
        self.overlay.hide()
        QTimer.singleShot(250, self._refresh_runtime)

    def _px(self, value: int) -> int:
        return max(1, round(value * self._ui_scale))

    def _apply_scale(self, scale: float, persist: bool = True) -> None:
        self._ui_scale = float(scale)
        if persist:
            self._settings.setValue("ui/scale", self._ui_scale)
        app = QApplication.instance()
        if app is not None:
            font = QFont("Segoe UI")
            font.setPointSize(max(8, round(9.5 * self._ui_scale)))
            app.setFont(font)
        self.setStyleSheet(self._stylesheet())
        self.setMinimumSize(self._px(self._BASE_MIN_WIDTH), self._px(self._BASE_MIN_HEIGHT))
        self.resize(self._px(self._BASE_WIDTH), self._px(self._BASE_HEIGHT))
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

    def _stylesheet(self) -> str:
        p = self._px
        return f"""
        QWidget {{ color:{TEXT}; font-family:'Inter','Segoe UI',sans-serif; font-size:{p(12)}px; }}
        QMainWindow {{ background:{BG}; }}
        QFrame#rail {{ background:#0b0c10; border-right:1px solid {BORDER_2}; }}
        QFrame#explorer, QFrame#copilot {{ background:{PANEL}; border:1px solid {BORDER}; border-radius:{p(10)}px; }}
        QFrame#editor {{ background:{BG}; border:1px solid {BORDER}; border-radius:{p(10)}px; }}
        QFrame#topbar, QFrame#statusbar {{ background:{PANEL}; border:1px solid {BORDER}; border-radius:{p(10)}px; }}
        QLabel#brand {{ color:{WHITE}; font-size:{p(19)}px; font-weight:900; letter-spacing:1px; }}
        QLabel#muted {{ color:{MUTED}; }}
        QLabel#section {{ color:#71717a; font-size:{p(10)}px; font-weight:800; letter-spacing:1.2px; }}
        QPushButton {{ background:#17191f; color:#d4d4d8; border:1px solid {BORDER}; border-radius:{p(7)}px; padding:{p(7)}px {p(10)}px; }}
        QPushButton:hover {{ background:#20232b; border-color:#3b3e49; }}
        QPushButton:pressed {{ background:#111217; }}
        QPushButton#primary {{ background:{VIOLET}; color:white; border:0; font-weight:800; }}
        QPushButton#primary:hover {{ background:#9a8cff; }}
        QPushButton#rail {{ background:transparent; border:0; border-radius:{p(7)}px; color:#71717a; font-size:{p(17)}px; padding:{p(8)}px; }}
        QPushButton#rail:hover {{ background:#181a21; color:white; }}
        QPushButton#rail:checked {{ background:#211d3c; color:{VIOLET}; }}
        QLineEdit, QPlainTextEdit {{ background:#0b0c10; color:#e4e4e7; border:1px solid {BORDER}; border-radius:{p(7)}px; selection-background-color:#3730a3; }}
        QLineEdit {{ padding:{p(7)}px {p(9)}px; }}
        QPlainTextEdit {{ padding:{p(10)}px; font-family:'Cascadia Code','Consolas',monospace; font-size:{p(12)}px; }}
        QTextBrowser {{ background:#0b0c10; color:#d4d4d8; border:0; padding:{p(10)}px; }}
        QListWidget {{ background:transparent; border:0; outline:0; }}
        QListWidget::item {{ padding:{p(7)}px {p(8)}px; border-radius:{p(6)}px; color:#a1a1aa; }}
        QListWidget::item:hover {{ background:#181a21; color:white; }}
        QListWidget::item:selected {{ background:#211d3c; color:white; }}
        QComboBox {{ background:#17191f; color:#d4d4d8; border:1px solid {BORDER}; border-radius:{p(7)}px; padding:{p(6)}px {p(8)}px; min-width:{p(74)}px; }}
        QComboBox QAbstractItemView {{ background:#111217; color:#e4e4e7; selection-background-color:#211d3c; }}
        """

    def _build_shortcuts(self) -> None:
        for sequence, callback in (("Ctrl+Shift+O", self.toggle_overlay), ("Ctrl+Enter", self.send_prompt), ("F5", self._refresh_all), ("Ctrl+B", self.toggle_sidebar), ("Ctrl+Alt+B", self.toggle_copilot)):
            action = QAction(self)
            action.setShortcut(QKeySequence(sequence))
            action.triggered.connect(callback)
            self.addAction(action)

    def _build_ui(self) -> None:
        root = QWidget()
        root_layout = QHBoxLayout(root)
        root_layout.setContentsMargins(self._px(8), self._px(8), self._px(8), self._px(8))
        root_layout.setSpacing(self._px(8))
        self.setCentralWidget(root)
        self.rail = self._build_rail()
        root_layout.addWidget(self.rail)
        self.explorer = self._build_explorer()
        root_layout.addWidget(self.explorer)
        center = QWidget()
        center_layout = QVBoxLayout(center)
        center_layout.setContentsMargins(0, 0, 0, 0)
        center_layout.setSpacing(self._px(8))
        center_layout.addWidget(self._build_topbar())
        center_layout.addWidget(self._build_center(), 1)
        center_layout.addWidget(self._build_statusbar())
        root_layout.addWidget(center, 1)
        self.copilot = self._build_copilot()
        root_layout.addWidget(self.copilot)

    def _build_rail(self) -> QFrame:
        rail = QFrame(objectName="rail")
        rail.setFixedWidth(self._px(52))
        lay = QVBoxLayout(rail)
        lay.setContentsMargins(self._px(6), self._px(8), self._px(6), self._px(8))
        lay.setSpacing(self._px(5))
        brand = QLabel("R")
        brand.setAlignment(Qt.AlignmentFlag.AlignCenter)
        brand.setStyleSheet(f"color:{VIOLET};font-size:{self._px(22)}px;font-weight:900;")
        lay.addWidget(brand)
        self.rail_buttons = []
        for icon, tooltip, callback in (("⌂", "Overview", lambda: self.show_center_tab("Overview")), ("⌘", "Files", lambda: self.show_center_tab("Editor")), ("◈", "Simulator", lambda: self.show_center_tab("Simulator")), ("⑂", "Git", lambda: self.show_center_tab("Git")), ("✓", "Verification", lambda: self.show_center_tab("Verification"))):
            b = QPushButton(icon, objectName="rail")
            b.setToolTip(tooltip)
            b.setCheckable(True)
            b.clicked.connect(callback)
            self.rail_buttons.append(b)
            lay.addWidget(b)
        self.rail_buttons[0].setChecked(True)
        lay.addStretch(1)
        settings = QPushButton("⚙", objectName="rail")
        settings.setToolTip("Settings")
        settings.clicked.connect(lambda: self._append_chat("ROX", "Use the scale control in the top bar to change workspace size."))
        lay.addWidget(settings)
        return rail

    def _build_explorer(self) -> QFrame:
        frame = QFrame(objectName="explorer")
        frame.setFixedWidth(self._px(245))
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(self._px(10), self._px(10), self._px(10), self._px(10))
        lay.setSpacing(self._px(8))
        head = QHBoxLayout()
        title = QLabel("EXPLORER")
        title.setObjectName("section")
        head.addWidget(title)
        head.addStretch()
        collapse = QPushButton("‹")
        collapse.setFixedWidth(self._px(28))
        collapse.clicked.connect(self.toggle_sidebar)
        head.addWidget(collapse)
        lay.addLayout(head)
        self.project_name = QLabel(Path(self.orchestrator.project.root).name or "ROX Project")
        self.project_name.setStyleSheet("font-weight:800;color:white;padding:3px 5px;")
        lay.addWidget(self.project_name)
        self.file_filter = QLineEdit()
        self.file_filter.setPlaceholderText("Filter files…")
        self.file_filter.textChanged.connect(self._filter_files)
        lay.addWidget(self.file_filter)
        self.file_list = QListWidget()
        self.file_list.itemClicked.connect(self._open_file_item)
        lay.addWidget(self.file_list, 1)
        row = QHBoxLayout()
        refresh = QPushButton("Refresh")
        refresh.clicked.connect(self._refresh_files)
        row.addWidget(refresh)
        folder = QPushButton("Open")
        folder.clicked.connect(self._open_project)
        row.addWidget(folder)
        lay.addLayout(row)
        return frame

    def _build_topbar(self) -> QFrame:
        bar = QFrame(objectName="topbar")
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(self._px(12), self._px(8), self._px(12), self._px(8))
        title = QLabel("ROX")
        title.setObjectName("brand")
        lay.addWidget(title)
        crumb = QLabel(f"  /  {Path(self.orchestrator.project.root).name}")
        crumb.setObjectName("muted")
        lay.addWidget(crumb)
        lay.addStretch()
        self.runtime_pill = QLabel("● LOXY checking")
        self.runtime_pill.setStyleSheet(f"background:#16181e;border:1px solid {BORDER};border-radius:{self._px(14)}px;padding:{self._px(5)}px {self._px(10)}px;color:{CYAN};")
        lay.addWidget(self.runtime_pill)
        scale_label = QLabel("Scale")
        scale_label.setObjectName("muted")
        lay.addWidget(scale_label)
        self.scale_combo = QComboBox()
        self.scale_combo.addItems(["90%", "100%", "110%"])
        self.scale_combo.setCurrentText(f"{round(self._ui_scale * 100)}%")
        self.scale_combo.currentTextChanged.connect(lambda value: self._apply_scale(int(value[:-1]) / 100.0))
        self.scale_combo.setToolTip("Scale the ROX workspace UI")
        lay.addWidget(self.scale_combo)
        self.overlay_button = QPushButton("Show overlay")
        self.overlay_button.clicked.connect(self.toggle_overlay)
        lay.addWidget(self.overlay_button)
        return bar

    def _build_center(self) -> QWidget:
        frame = QFrame(objectName="editor")
        outer = QVBoxLayout(frame)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        tabs = QHBoxLayout()
        tabs.setContentsMargins(self._px(6), self._px(5), self._px(6), self._px(5))
        tabs.setSpacing(self._px(3))
        names = ("Overview", "Editor", "LOXY Chat", "Simulator", "Git", "Verification")
        for name in names:
            b = QPushButton(name)
            b.setCheckable(True)
            b.clicked.connect(lambda checked=False, n=name: self.show_center_tab(n))
            tabs.addWidget(b)
            self._tab_widgets[name] = b
        tabs.addStretch()
        outer.addLayout(tabs)
        self.center_stack = QStackedWidget()
        self.center_stack.addWidget(self._overview_view())
        self.center_stack.addWidget(self._editor_view())
        self.center_stack.addWidget(self._chat_view())
        self.center_stack.addWidget(self._sim_view())
        self.center_stack.addWidget(self._git_view())
        self.center_stack.addWidget(self._verification_view())
        outer.addWidget(self.center_stack, 1)
        self.show_center_tab("Overview")
        return frame

    def _overview_view(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(self._px(16), self._px(16), self._px(16), self._px(16))
        welcome = QLabel("Good to build.\n\nROX is your robotics engineering workspace.")
        welcome.setStyleSheet(f"font-size:{self._px(28)}px;font-weight:850;color:{WHITE};")
        lay.addWidget(welcome)
        sub = QLabel("Inspect code, talk to LOXY, control a simulator, inspect Git, and verify results — from one surface.")
        sub.setObjectName("muted")
        sub.setStyleSheet(f"font-size:{self._px(13)}px;")
        lay.addWidget(sub)
        cards = QHBoxLayout()
        self.overview_ai = self._metric_card(cards, "LOXY", "Starting…", CYAN)
        self.overview_sim = self._metric_card(cards, "SIMULATOR", "Detecting…", VIOLET)
        self.overview_git = self._metric_card(cards, "GIT", "Checking…", SUCCESS)
        self.overview_exec = self._metric_card(cards, "EXECUTION", "Idle", WHITE)
        lay.addLayout(cards)
        card = QFrame()
        card.setStyleSheet(f"background:{PANEL_2};border:1px solid {BORDER};border-radius:{self._px(10)}px;")
        cl = QVBoxLayout(card)
        label = QLabel("LOXY command center")
        label.setStyleSheet(f"font-size:{self._px(17)}px;font-weight:800;")
        cl.addWidget(label)
        hint = QLabel("Try: inspect project · loxy status · observe simulator · git status")
        hint.setObjectName("muted")
        cl.addWidget(hint)
        self.overview_output = QTextBrowser()
        self.overview_output.setHtml("<b>Ready.</b><br>Ask LOXY to inspect or work on the current robotics project.")
        cl.addWidget(self.overview_output, 1)
        lay.addWidget(card, 1)
        return w

    def _metric_card(self, parent: QHBoxLayout, title: str, value: str, accent: str) -> QLabel:
        box = QFrame()
        box.setStyleSheet(f"background:{PANEL_2};border:1px solid {BORDER};border-radius:{self._px(10)}px;")
        bl = QVBoxLayout(box)
        t = QLabel(title)
        t.setObjectName("section")
        v = QLabel(value)
        v.setStyleSheet(f"font-size:{self._px(16)}px;font-weight:850;color:{accent};")
        bl.addWidget(t)
        bl.addWidget(v)
        parent.addWidget(box, 1)
        return v

    def _editor_view(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(0, 0, 0, 0)
        head = QHBoxLayout()
        self.editor_title = QLabel("No file selected")
        self.editor_title.setStyleSheet("font-weight:800;color:white;padding:6px 8px;")
        head.addWidget(self.editor_title)
        head.addStretch()
        self.save_button = QPushButton("Save")
        self.save_button.setObjectName("primary")
        self.save_button.setEnabled(False)
        self.save_button.clicked.connect(self._save_file)
        head.addWidget(self.save_button)
        ask = QPushButton("Ask LOXY")
        ask.clicked.connect(self._ask_file)
        head.addWidget(ask)
        lay.addLayout(head)
        self.editor = QPlainTextEdit()
        self.editor.setReadOnly(True)
        self.editor.textChanged.connect(self._editor_changed)
        lay.addWidget(self.editor, 1)
        return w

    def _chat_view(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(self._px(14), self._px(14), self._px(14), self._px(14))
        self.chat_history = QTextBrowser()
        self.chat_history.setHtml("<h3>LOXY</h3><p>Robotics engineering copilot ready.</p>")
        lay.addWidget(self.chat_history, 1)
        return w

    def _sim_view(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(self._px(14), self._px(14), self._px(14), self._px(14))
        row = QHBoxLayout()
        self.sim_title = QLabel("Simulator")
        self.sim_title.setStyleSheet(f"font-size:{self._px(20)}px;font-weight:850;")
        row.addWidget(self.sim_title)
        row.addStretch()
        for text, fn in (("Start", self._sim_start), ("Stop", self._sim_stop), ("Observe", self._sim_observe)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        lay.addLayout(row)
        self.sim_output = QTextBrowser()
        lay.addWidget(self.sim_output, 1)
        return w

    def _git_view(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(self._px(14), self._px(14), self._px(14), self._px(14))
        row = QHBoxLayout()
        for text, command in (("Status", "git status"), ("Diff", "git diff"), ("Branch", "git branch"), ("Log", "git log")):
            b = QPushButton(text)
            b.clicked.connect(lambda checked=False, c=command: self._git(c))
            row.addWidget(b)
        row.addStretch()
        lay.addLayout(row)
        self.git_output = QTextBrowser()
        lay.addWidget(self.git_output, 1)
        return w

    def _verification_view(self) -> QWidget:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(self._px(14), self._px(14), self._px(14), self._px(14))
        title = QLabel("Verification")
        title.setStyleSheet(f"font-size:{self._px(20)}px;font-weight:850;")
        lay.addWidget(title)
        self.verification_output = QTextBrowser()
        lay.addWidget(self.verification_output, 1)
        return w

    def _build_copilot(self) -> QFrame:
        frame = QFrame(objectName="copilot")
        frame.setFixedWidth(self._px(360))
        lay = QVBoxLayout(frame)
        lay.setContentsMargins(self._px(12), self._px(12), self._px(12), self._px(12))
        lay.setSpacing(self._px(8))
        head = QHBoxLayout()
        title = QLabel("LOXY")
        title.setStyleSheet(f"font-size:{self._px(17)}px;font-weight:850;color:white;")
        head.addWidget(title)
        pill = QLabel("AI COPILOT")
        pill.setStyleSheet(f"color:{CYAN};font-size:{self._px(9)}px;font-weight:800;")
        head.addWidget(pill)
        head.addStretch()
        close = QPushButton("×")
        close.setFixedWidth(self._px(28))
        close.clicked.connect(self.toggle_copilot)
        head.addWidget(close)
        lay.addLayout(head)
        desc = QLabel("Plan, inspect, implement, test and verify with evidence.")
        desc.setObjectName("muted")
        lay.addWidget(desc)
        self.copilot_history = QTextBrowser()
        self.copilot_history.setHtml("<b>LOXY</b><br>What are we building?")
        lay.addWidget(self.copilot_history, 1)
        self.prompt = PromptEditor()
        self.prompt.setPlaceholderText("Ask LOXY to inspect, explain, plan, or act…")
        self.prompt.setFixedHeight(self._px(100))
        self.prompt.send_requested.connect(self.send_prompt)
        lay.addWidget(self.prompt)
        row = QHBoxLayout()
        row.addWidget(QLabel("Enter to send · Shift+Enter for newline"), 1)
        send = QPushButton("Send")
        send.setObjectName("primary")
        send.clicked.connect(self.send_prompt)
        row.addWidget(send)
        lay.addLayout(row)
        return frame

    def _build_statusbar(self) -> QFrame:
        bar = QFrame(objectName="statusbar")
        lay = QHBoxLayout(bar)
        lay.setContentsMargins(self._px(10), self._px(5), self._px(10), self._px(5))
        self.status_text = QLabel("Ready")
        self.status_text.setObjectName("muted")
        lay.addWidget(self.status_text)
        lay.addStretch()
        root = QLabel(str(self.orchestrator.project.root))
        root.setObjectName("muted")
        lay.addWidget(root)
        return bar

    def show_center_tab(self, name: str) -> None:
        names = ["Overview", "Editor", "LOXY Chat", "Simulator", "Git", "Verification"]
        if name not in names:
            return
        self.center_stack.setCurrentIndex(names.index(name))
        for n, button in self._tab_widgets.items():
            button.setChecked(n == name)
        if name == "Git":
            self._git("git status")
        elif name == "Simulator":
            self._sim_observe()
        elif name == "Verification":
            self._refresh_verification()
        elif name in {"LOXY Chat", "Overview"}:
            if hasattr(self, "prompt"):
                self.prompt.setFocus()

    def toggle_sidebar(self) -> None:
        self._sidebar_collapsed = not self._sidebar_collapsed
        self.explorer.setVisible(not self._sidebar_collapsed)

    def toggle_copilot(self) -> None:
        self._right_collapsed = not self._right_collapsed
        self.copilot.setVisible(not self._right_collapsed)

    def toggle_overlay(self) -> None:
        if self.overlay.isVisible():
            self.overlay.hide()
        else:
            self.overlay.show()
            self.overlay.raise_()
            self.overlay.activateWindow()
            self.overlay.input.setFocus()
        self.overlay_button.setText("Hide overlay" if self.overlay.isVisible() else "Show overlay")

    def _refresh_files(self) -> None:
        self.file_list.clear()
        try:
            files = self.orchestrator.files.list_files(limit=500)
            for item in files:
                path = str(item.get("path", item) if isinstance(item, dict) else item)
                self.file_list.addItem(QListWidgetItem(path))
        except Exception as exc:
            self._set_status(f"File index error: {exc}", error=True)

    def _filter_files(self, text: str) -> None:
        needle = text.lower().strip()
        for i in range(self.file_list.count()):
            item = self.file_list.item(i)
            item.setHidden(bool(needle and needle not in item.text().lower()))

    def _open_file_item(self, item: QListWidgetItem) -> None:
        relative = item.text()
        try:
            content = self.orchestrator.files.read_text(relative)
            self._active_file = relative
            self._file_original = str(content)
            self.editor.blockSignals(True)
            self.editor.setPlainText(str(content))
            self.editor.blockSignals(False)
            self.editor.setReadOnly(False)
            self.editor_title.setText(relative)
            self.save_button.setEnabled(False)
            self.show_center_tab("Editor")
            self._set_status(f"Opened {relative}")
        except Exception as exc:
            QMessageBox.warning(self, "Could not open file", str(exc))

    def _editor_changed(self) -> None:
        if self._active_file:
            self.save_button.setEnabled(self.editor.toPlainText() != self._file_original)

    def _save_file(self) -> None:
        if not self._active_file:
            return
        try:
            self.orchestrator.files.write_text(self._active_file, self.editor.toPlainText())
            self._file_original = self.editor.toPlainText()
            self.save_button.setEnabled(False)
            self._set_status(f"Saved {self._active_file}")
        except Exception as exc:
            QMessageBox.critical(self, "Save failed", str(exc))

    def _ask_file(self) -> None:
        if not self._active_file:
            return
        self.prompt.setPlainText(f"Inspect {self._active_file} and explain the most important improvement.")
        self.send_prompt()

    def send_prompt(self) -> None:
        text = self.prompt.toPlainText().strip()
        if not text:
            return
        self.prompt.clear()
        self._append_chat("You", text)
        self._set_status("LOXY is working…")
        QApplication.processEvents()
        try:
            result = self.orchestrator.handle(text)
            rendered = self._render_result(result)
            self._append_chat("LOXY", rendered)
            self.overview_output.setHtml(rendered)
            self.status_text.setText("LOXY completed")
        except Exception as exc:
            self._append_chat("ROX", f"<span style='color:{DANGER}'>{html.escape(str(exc))}</span>")
            self._set_status("LOXY request failed", error=True)

    def _append_chat(self, speaker: str, message: str) -> None:
        safe = message if message.startswith("<") else html.escape(message).replace("\n", "<br>")
        existing = self.copilot_history.toHtml()
        self.copilot_history.setHtml(existing + f"<hr><b>{html.escape(speaker)}</b><br>{safe}")
        self.copilot_history.verticalScrollBar().setValue(self.copilot_history.verticalScrollBar().maximum())
        self.chat_history.setHtml(self.copilot_history.toHtml())

    def _render_result(self, result: object) -> str:
        if result is None:
            return "Done. No additional output was returned."
        if isinstance(result, str):
            return html.escape(result).replace("\n", "<br>")
        return f"<pre>{html.escape(repr(result))}</pre>"

    def _refresh_runtime(self) -> None:
        cloud = getattr(self.orchestrator, "cloud_loxy", None)
        configured = bool(cloud is not None and getattr(cloud, "configured", False))
        if configured:
            model = getattr(cloud, "deployment_name", None) or getattr(cloud, "model", None) or "LOXY"
            self.runtime_pill.setText(f"● {model} ready")
            self.runtime_pill.setStyleSheet(f"background:#102019;border:1px solid #1f4b37;border-radius:{self._px(14)}px;padding:{self._px(5)}px {self._px(10)}px;color:{SUCCESS};")
            self.overview_ai.setText("Ready")
        else:
            self.runtime_pill.setText("● LOXY not configured")
            self.runtime_pill.setStyleSheet(f"background:#241b11;border:1px solid #4b351f;border-radius:{self._px(14)}px;padding:{self._px(5)}px {self._px(10)}px;color:#f59e0b;")
            self.overview_ai.setText("Not configured")

    def _sim_observe(self) -> None:
        adapter = getattr(self.orchestrator, "adapter", None)
        if adapter is None:
            self.sim_title.setText("No simulator detected")
            self.sim_output.setHtml("<b>No simulator adapter detected.</b><br>ROX will detect supported projects when a simulator project is opened.")
            self.overview_sim.setText("None")
            return
        try:
            result = adapter.observe()
            self.sim_title.setText(type(adapter).__name__.replace("Adapter", ""))
            self.sim_output.setHtml(f"<pre>{html.escape(repr(result))}</pre>")
            self.overview_sim.setText("Connected")
        except Exception as exc:
            self.sim_output.setHtml(f"<span style='color:{DANGER}'>{html.escape(str(exc))}</span>")

    def _sim_start(self) -> None:
        adapter = getattr(self.orchestrator, "adapter", None)
        if adapter is None:
            return
        try:
            self._set_status("Starting simulator…")
            result = adapter.start()
            self.sim_output.setHtml(f"<pre>{html.escape(repr(result))}</pre>")
            self._set_status("Simulator started")
        except Exception as exc:
            QMessageBox.warning(self, "Simulator start failed", str(exc))

    def _sim_stop(self) -> None:
        adapter = getattr(self.orchestrator, "adapter", None)
        if adapter is None:
            return
        try:
            result = adapter.stop()
            self.sim_output.setHtml(f"<pre>{html.escape(repr(result))}</pre>")
            self._set_status("Simulator stopped")
        except Exception as exc:
            QMessageBox.warning(self, "Simulator stop failed", str(exc))

    def _git(self, command: str) -> None:
        git = self.orchestrator.git
        try:
            if command == "git status":
                result = git.status()
            elif command == "git diff":
                result = git.diff()
            elif command == "git branch":
                result = git.branch()
            else:
                result = git.log(20)
            self.git_output.setHtml(f"<pre>{html.escape(repr(result))}</pre>")
            self.overview_git.setText("Clean / inspected")
        except Exception as exc:
            self.git_output.setHtml(f"<span style='color:{DANGER}'>{html.escape(str(exc))}</span>")

    def _refresh_verification(self) -> None:
        events = getattr(self.orchestrator, "events", [])
        state = getattr(getattr(self.orchestrator, "state", None), "value", str(getattr(self.orchestrator, "state", "unknown")))
        failures = [e for e in events if "fail" in str(e).lower()]
        self.verification_output.setHtml(f"<b>Runtime state:</b> {html.escape(state)}<br><b>Events:</b> {len(events)}<br><b>Failures observed:</b> {len(failures)}<br><br>ROX treats model output as a proposal; verification comes from tool/runtime evidence.")

    def _refresh_all(self) -> None:
        self._refresh_files()
        self._refresh_runtime()
        self._sim_observe()
        self._git("git status")
        self._refresh_verification()

    def _open_project(self) -> None:
        try:
            os.startfile(str(self.orchestrator.project.root))
        except Exception as exc:
            QMessageBox.warning(self, "Could not open folder", str(exc))

    def _set_status(self, text: str, error: bool = False) -> None:
        self.status_text.setText(text)
        self.status_text.setStyleSheet(f"color:{DANGER if error else MUTED};")


__all__ = ["ModernWorkspaceWindow", "PromptEditor"]

from __future__ import annotations

import html
from pathlib import Path

from PySide6.QtCore import QTimer, QUrl, Qt
from PySide6.QtGui import QAction, QDesktopServices, QKeySequence
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QStackedWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from rox.core.orchestrator import Orchestrator
from rox.ui.account import AccountWindow
from rox.ui.command_runner import CommandRunner
from rox.ui.overlay import OverlayBar
from rox.ui.theme import ACCENT, DANGER, MUTED, SUCCESS, TEXT, card_style, pill_style


class WorkspaceWindow(QMainWindow):
    """ROX desktop workspace: agent, files, simulator, Git, activity and verification."""

    def __init__(self, orchestrator: Orchestrator, overlay: OverlayBar):
        super().__init__()
        self.orchestrator = orchestrator
        self.overlay = overlay
        self.runner = CommandRunner()
        self.runner.finished.connect(self._command_finished)
        self.runner.failed.connect(self._command_failed)
        self.overlay.result_ready.connect(self._overlay_result)
        self._pending_text = ""
        self._active_file = ""
        self._busy = False

        self.setWindowTitle("ROX — Robotics Engineering Workspace")
        self.resize(1440, 900)
        self.setMinimumSize(1100, 720)

        self._build_actions()
        root = QWidget()
        self.setCentralWidget(root)
        outer = QHBoxLayout(root)
        outer.setContentsMargins(12, 12, 12, 12)
        outer.setSpacing(10)
        outer.addWidget(self._build_sidebar())

        main = QVBoxLayout()
        main.setSpacing(10)
        main.addLayout(self._build_header())
        self.pages = QStackedWidget()
        self.pages.addWidget(self._build_overview())
        self.pages.addWidget(self._build_files_page())
        self.pages.addWidget(self._build_simulator_page())
        self.pages.addWidget(self._build_git_page())
        self.pages.addWidget(self._build_activity_page())
        self.pages.addWidget(self._build_verification_page())
        main.addWidget(self.pages, 1)
        outer.addLayout(main, 1)

        self._refresh_all()
        QTimer.singleShot(250, self._update_status)

    def _build_actions(self) -> None:
        send = QAction(self)
        send.setShortcut(QKeySequence("Ctrl+Enter"))
        send.triggered.connect(self.run_command)
        self.addAction(send)
        overlay = QAction(self)
        overlay.setShortcut(QKeySequence("Ctrl+Shift+O"))
        overlay.triggered.connect(self.toggle_overlay)
        self.addAction(overlay)
        refresh = QAction(self)
        refresh.setShortcut(QKeySequence("F5"))
        refresh.triggered.connect(self._refresh_all)
        self.addAction(refresh)

    def _build_sidebar(self) -> QFrame:
        sidebar = QFrame()
        sidebar.setFixedWidth(230)
        sidebar.setStyleSheet(card_style())
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(14, 16, 14, 14)
        side.setSpacing(6)

        logo = QLabel("ROX")
        logo.setStyleSheet(f"font-size:30px;font-weight:900;color:{ACCENT};")
        side.addWidget(logo)
        sub = QLabel("AI Robotics Engineering Workspace")
        sub.setWordWrap(True)
        sub.setStyleSheet(f"color:{MUTED};font-size:11px;")
        side.addWidget(sub)
        side.addSpacing(14)

        self.nav_buttons: list[QPushButton] = []
        labels = ("Overview", "Files", "Simulator", "Git", "Activity", "Verification")
        for index, label in enumerate(labels):
            button = QPushButton(label)
            button.setCheckable(True)
            button.setAutoExclusive(True)
            button.setMinimumHeight(38)
            button.clicked.connect(lambda checked, i=index: self._select_page(i))
            self.nav_buttons.append(button)
            side.addWidget(button)
        self.nav_buttons[0].setChecked(True)
        side.addStretch(1)

        project = QLabel("PROJECT")
        project.setStyleSheet(f"color:{MUTED};font-size:10px;font-weight:800;letter-spacing:1px;")
        side.addWidget(project)
        self.project_label = QLabel(str(self.orchestrator.project.root))
        self.project_label.setWordWrap(True)
        self.project_label.setToolTip(str(self.orchestrator.project.root))
        self.project_label.setStyleSheet(f"color:{TEXT};font-size:10px;")
        side.addWidget(self.project_label)

        open_folder = QPushButton("Open project folder")
        open_folder.clicked.connect(self._open_project_folder)
        side.addWidget(open_folder)
        account = QPushButton("Account")
        account.clicked.connect(self.show_account)
        side.addWidget(account)
        return sidebar

    def _build_header(self) -> QHBoxLayout:
        header = QHBoxLayout()
        title_box = QVBoxLayout()
        title = QLabel("ROX Workspace")
        title.setStyleSheet("font-size:25px;font-weight:850;")
        title_box.addWidget(title)
        desc = QLabel("Plan → inspect → act → verify. Local LOXY, tools and simulator state stay visible.")
        desc.setStyleSheet(f"color:{MUTED};")
        title_box.addWidget(desc)
        header.addLayout(title_box)
        header.addStretch()
        self.live = QLabel("●  checking LOXY")
        self.live.setStyleSheet(pill_style(MUTED))
        header.addWidget(self.live)
        self.overlay_button = QPushButton("Show overlay")
        self.overlay_button.clicked.connect(self.toggle_overlay)
        header.addWidget(self.overlay_button)
        return header

    def _card(self, title: str, subtitle: str = "") -> tuple[QFrame, QVBoxLayout]:
        card = QFrame()
        card.setStyleSheet(card_style())
        layout = QVBoxLayout(card)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(9)
        label = QLabel(title)
        label.setStyleSheet("font-size:17px;font-weight:800;")
        layout.addWidget(label)
        if subtitle:
            sub = QLabel(subtitle)
            sub.setStyleSheet(f"color:{MUTED};")
            layout.addWidget(sub)
        return card, layout

    def _metric(self, parent: QVBoxLayout, title: str, value: str, color: str = TEXT) -> QLabel:
        box = QFrame()
        box.setStyleSheet(card_style())
        lay = QVBoxLayout(box)
        lay.setContentsMargins(12, 10, 12, 10)
        a = QLabel(title.upper())
        a.setStyleSheet(f"color:{MUTED};font-size:9px;font-weight:800;")
        b = QLabel(value)
        b.setStyleSheet(f"color:{color};font-size:16px;font-weight:800;")
        lay.addWidget(a)
        lay.addWidget(b)
        parent.addWidget(box, 1)
        return b

    def _build_overview(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        metrics = QHBoxLayout()
        self.metric_ai = self._metric(metrics, "AI", "Checking…")
        self.metric_sim = self._metric(metrics, "Simulator", "Checking…")
        self.metric_git = self._metric(metrics, "Git", "Checking…")
        self.metric_state = self._metric(metrics, "Execution", "Idle")
        layout.addLayout(metrics)

        split = QSplitter(Qt.Orientation.Horizontal)
        chat, chat_layout = self._card("LOXY command center", "Natural language for planning; explicit controls for critical operations.")
        top = QHBoxLayout()
        self.command_hint = QLabel("Try: inspect project · loxy status · git status · observe simulator")
        self.command_hint.setStyleSheet(f"color:{MUTED};font-size:11px;")
        top.addWidget(self.command_hint)
        top.addStretch()
        clear = QPushButton("Clear")
        clear.clicked.connect(self._clear_chat)
        top.addWidget(clear)
        chat_layout.addLayout(top)
        self.output = QTextBrowser()
        self.output.setOpenExternalLinks(True)
        self.output.setHtml("<h3>Welcome to ROX</h3><p>Ask LOXY to inspect a robotics project, explain an error, plan a change, or verify a requirement.</p>")
        chat_layout.addWidget(self.output, 1)
        composer = QHBoxLayout()
        self.input = QPlainTextEdit()
        self.input.setPlaceholderText("What should ROX do?  Ctrl+Enter to send • Shift+Enter for a new line")
        self.input.setFixedHeight(68)
        composer.addWidget(self.input, 1)
        self.send = QPushButton("Run")
        self.send.setMinimumSize(92, 48)
        self.send.setStyleSheet(f"QPushButton{{background:{ACCENT};border:0;font-weight:800;padding:10px 18px;}}QPushButton:hover{{background:#9D90FF;}}")
        self.send.clicked.connect(self.run_command)
        composer.addWidget(self.send)
        chat_layout.addLayout(composer)
        split.addWidget(chat)

        right, right_layout = self._card("Quick actions", "These buttons call the same ROX services used by the agent.")
        for text, callback in (
            ("Inspect project", lambda: self._quick("inspect project")),
            ("LOXY status", lambda: self._quick("loxy status")),
            ("Observe simulator", lambda: self._quick("observe simulator")),
            ("Git status", lambda: self._quick("git status")),
            ("Git diff", lambda: self._quick("git diff")),
        ):
            b = QPushButton(text)
            b.setMinimumHeight(38)
            b.clicked.connect(callback)
            right_layout.addWidget(b)
        right_layout.addSpacing(8)
        note = QLabel("Overlay: Ctrl+Shift+O\nRefresh: F5\nThe overlay starts hidden.")
        note.setStyleSheet(f"color:{MUTED};font-size:11px;")
        right_layout.addWidget(note)
        right_layout.addStretch(1)
        split.addWidget(right)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 1)
        layout.addWidget(split, 1)
        return page

    def _build_files_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        split = QSplitter(Qt.Orientation.Horizontal)
        left, left_layout = self._card("Project files", "Search and edit text files inside the selected project root.")
        search = QLineEdit()
        search.setPlaceholderText("Filter files…")
        search.textChanged.connect(self._filter_files)
        left_layout.addWidget(search)
        self.files_list = QListWidget()
        self.files_list.itemClicked.connect(self._open_file)
        left_layout.addWidget(self.files_list, 1)
        row = QHBoxLayout()
        refresh = QPushButton("Refresh")
        refresh.clicked.connect(self._refresh_files)
        row.addWidget(refresh)
        open_folder = QPushButton("Open folder")
        open_folder.clicked.connect(self._open_project_folder)
        row.addWidget(open_folder)
        left_layout.addLayout(row)
        split.addWidget(left)

        right, right_layout = self._card("Editor", "ROX never silently writes files. Saving is an explicit user action.")
        head = QHBoxLayout()
        self.file_title = QLabel("No file selected")
        self.file_title.setStyleSheet("font-size:16px;font-weight:800;")
        head.addWidget(self.file_title)
        head.addStretch()
        self.save_file = QPushButton("Save")
        self.save_file.setEnabled(False)
        self.save_file.clicked.connect(self._save_active_file)
        head.addWidget(self.save_file)
        self.ask_edit = QPushButton("Ask LOXY")
        self.ask_edit.setEnabled(False)
        self.ask_edit.clicked.connect(self._ask_loxy_to_edit)
        head.addWidget(self.ask_edit)
        right_layout.addLayout(head)
        self.editor = QPlainTextEdit()
        self.editor.setReadOnly(True)
        self.editor.textChanged.connect(self._editor_changed)
        right_layout.addWidget(self.editor, 1)
        split.addWidget(right)
        split.setStretchFactor(0, 1)
        split.setStretchFactor(1, 3)
        layout.addWidget(split, 1)
        return page

    def _build_simulator_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        top, top_layout = self._card("Simulator control", "ROX detects Godot, MuJoCo, Gazebo, Webots and Isaac projects where supported.")
        row = QHBoxLayout()
        self.sim_name = QLabel("Detecting…")
        self.sim_name.setStyleSheet("font-size:20px;font-weight:850;")
        row.addWidget(self.sim_name)
        row.addStretch()
        self.sim_start = QPushButton("Start")
        self.sim_stop = QPushButton("Stop")
        self.sim_observe = QPushButton("Observe")
        self.sim_start.clicked.connect(self._sim_start)
        self.sim_stop.clicked.connect(self._sim_stop)
        self.sim_observe.clicked.connect(lambda: self._quick("observe simulator"))
        row.addWidget(self.sim_start)
        row.addWidget(self.sim_stop)
        row.addWidget(self.sim_observe)
        top_layout.addLayout(row)
        self.sim_output = QTextBrowser()
        top_layout.addWidget(self.sim_output, 1)
        layout.addWidget(top, 1)
        return page

    def _build_git_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        card, card_layout = self._card("Git workspace", "Read-only inspection is immediate; mutating Git operations remain explicit.")
        row = QHBoxLayout()
        for label, command in (("Status", "git status"), ("Diff", "git diff"), ("Branch", "git branch"), ("Log", "git log")):
            b = QPushButton(label)
            b.clicked.connect(lambda checked=False, c=command: self._git_command(c))
            row.addWidget(b)
        card_layout.addLayout(row)
        self.git_output = QTextBrowser()
        card_layout.addWidget(self.git_output, 1)
        layout.addWidget(card, 1)
        return page

    def _build_activity_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        card, card_layout = self._card("Agent activity", "Every tool call, failure and state transition is visible here.")
        row = QHBoxLayout()
        row.addStretch()
        refresh = QPushButton("Refresh")
        refresh.clicked.connect(self._refresh_activity)
        row.addWidget(refresh)
        card_layout.addLayout(row)
        self.activity = QTextBrowser()
        card_layout.addWidget(self.activity, 1)
        layout.addWidget(card, 1)
        return page

    def _build_verification_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        card, card_layout = self._card("Verification", "A model answer is not proof. ROX surfaces runtime and simulator evidence separately.")
        self.verification = QTextBrowser()
        card_layout.addWidget(self.verification, 1)
        layout.addWidget(card, 1)
        return page

    def _select_page(self, index: int) -> None:
        self.pages.setCurrentIndex(index)
        if index == 1:
            self._refresh_files()
        elif index == 2:
            self._refresh_simulator()
        elif index == 3:
            self._git_command("git status")
        elif index == 4:
            self._refresh_activity()
        elif index == 5:
            self._refresh_verification()

    def toggle_overlay(self) -> None:
        if self.overlay.isVisible():
            self.overlay.hide()
        else:
            self.overlay.show()
            self.overlay.raise_()
            self.overlay.activateWindow()
            self.overlay.input.setFocus()
        self._update_overlay_button()

    def _update_overlay_button(self) -> None:
        self.overlay_button.setText("Hide overlay" if self.overlay.isVisible() else "Show overlay")

    def _update_status(self) -> None:
        cloud = getattr(self.orchestrator, "cloud_loxy", None)
        configured = bool(cloud is not None and getattr(cloud, "configured", False))
        if configured:
            model = getattr(cloud, "deployment_name", None) or getattr(cloud, "model", None) or "local LOXY"
            self.live.setText(f"●  LOXY • {model}")
            self.live.setStyleSheet(pill_style(SUCCESS))
            self.metric_ai.setText(str(model))
            self.metric_ai.setStyleSheet(f"color:{SUCCESS};font-size:16px;font-weight:800;")
        else:
            self.live.setText("●  LOXY offline")
            self.live.setStyleSheet(pill_style(DANGER))
            self.metric_ai.setText("Offline")
            self.metric_ai.setStyleSheet(f"color:{DANGER};font-size:16px;font-weight:800;")
        adapter = getattr(self.orchestrator, "adapter", None)
        self.metric_sim.setText(adapter.name if adapter else "None")
        self.sim_name.setText(adapter.name if adapter else "No adapter detected")
        self.metric_state.setText(str(getattr(self.orchestrator, "state", "idle")))
        self.metric_git.setText("Repository" if self.orchestrator.git.is_repository() else "No repo")
        self._refresh_simulator()
        self._update_overlay_button()

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.input.setEnabled(not busy)
        self.send.setEnabled(not busy)

    def _quick(self, text: str) -> None:
        self.input.setPlainText(text)
        self.run_command()

    def run_command(self) -> None:
        if self._busy:
            return
        text = self.input.toPlainText().strip()
        if not text:
            return
        self._pending_text = text
        self.output.append(f"<p style='color:{ACCENT}'><b>You</b></p><p>{html.escape(text)}</p>")
        self._set_busy(True)
        self.runner.run(self.orchestrator.handle, text)

    def _command_finished(self, result) -> None:
        result = str(result or "")
        if result.startswith("Approval required"):
            choice = QMessageBox.question(self, "ROX approval required", result + "\n\nAllow this operation?", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
            if choice == QMessageBox.StandardButton.Yes:
                self._set_busy(True)
                self.runner.run(self.orchestrator.approve, self._pending_text)
                return
            result = "Cancelled by user."
        self._append_rox_result(result)
        self.input.clear()
        self._set_busy(False)
        self.input.setFocus()
        self._refresh_all()

    def _append_rox_result(self, result: str) -> None:
        safe = html.escape(result).replace("\n", "<br>")
        self.output.append(f"<p><b>LOXY / ROX</b></p><p>{safe}</p>")
        self.output.verticalScrollBar().setValue(self.output.verticalScrollBar().maximum())

    def _overlay_result(self, result: str) -> None:
        self._append_rox_result(result)
        self._refresh_all()

    def _command_failed(self, error: str) -> None:
        self.output.append(f"<p style='color:{DANGER}'><b>ROX error</b><br>{html.escape(str(error))}</p>")
        self._set_busy(False)
        self.input.setFocus()
        self._refresh_all()

    def _clear_chat(self) -> None:
        self.output.clear()
        self.output.setHtml("<h3>Conversation cleared</h3><p>Ask LOXY a new engineering question.</p>")

    def _open_project_folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.orchestrator.project.root)))

    def _refresh_files(self) -> None:
        if not hasattr(self, "files_list"):
            return
        self.files_list.clear()
        try:
            for path in self.orchestrator.files.list_files(limit=1000):
                self.files_list.addItem(path)
        except Exception as exc:
            self.files_list.addItem(f"Unable to list project: {exc}")

    def _filter_files(self, text: str) -> None:
        query = text.lower().strip()
        for i in range(self.files_list.count()):
            item = self.files_list.item(i)
            item.setHidden(bool(query) and query not in item.text().lower())

    def _open_file(self, item) -> None:
        relative = item.text()
        if relative.startswith("Unable to list project:"):
            return
        try:
            suffix = Path(relative).suffix.lower()
            if suffix in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".zip", ".exe", ".dll", ".bin", ".onnx", ".pt", ".pth"}:
                self.file_title.setText(f"{relative}  •  binary file")
                self.editor.setPlainText("Binary/media/model file. Open it from the project folder or use a registered ROX tool.")
                self.editor.setReadOnly(True)
                self.save_file.setEnabled(False)
                self.ask_edit.setEnabled(False)
                self._active_file = ""
                return
            content = self.orchestrator.files.read_text(relative)
            if len(content) > 600_000:
                content = content[:600_000] + "\n\n[ROX preview truncated at 600,000 characters]"
            self._active_file = relative
            self.file_title.setText(relative)
            self.editor.blockSignals(True)
            self.editor.setReadOnly(False)
            self.editor.setPlainText(content)
            self.editor.blockSignals(False)
            self.save_file.setEnabled(True)
            self.ask_edit.setEnabled(True)
            self._editor_changed()
        except Exception as exc:
            QMessageBox.warning(self, "Could not open file", str(exc))

    def _editor_changed(self) -> None:
        if hasattr(self, "save_file"):
            self.save_file.setEnabled(bool(self._active_file))
            if self._active_file:
                self.file_title.setText(f"{self._active_file}  •  modified")

    def _save_active_file(self) -> None:
        if not self._active_file:
            return
        choice = QMessageBox.question(self, "Save project file", f"Write changes to:\n{self._active_file}?", QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Cancel, QMessageBox.StandardButton.Cancel)
        if choice != QMessageBox.StandardButton.Save:
            return
        try:
            self.orchestrator.files.write_text(self._active_file, self.editor.toPlainText())
            self.file_title.setText(f"{self._active_file}  •  saved")
            self._refresh_activity()
        except Exception as exc:
            QMessageBox.critical(self, "Save failed", str(exc))

    def _ask_loxy_to_edit(self) -> None:
        if not self._active_file:
            return
        self._select_page(0)
        self.nav_buttons[0].setChecked(True)
        self.input.setPlainText(f"Inspect {self._active_file} and propose the smallest safe edit for my request. Do not modify anything until you explain the plan and verification evidence.")
        self.input.setFocus()

    def _sim_start(self) -> None:
        adapter = getattr(self.orchestrator, "adapter", None)
        if not adapter:
            self.sim_output.setHtml("<p>No simulator adapter detected.</p>")
            return
        if adapter.name.lower() == "godot":
            self._run_explicit("start godot")
        else:
            self.sim_output.setHtml("<p>Start is not yet exposed as a named UI command for this adapter. Use LOXY or the adapter bridge.</p>")

    def _sim_stop(self) -> None:
        adapter = getattr(self.orchestrator, "adapter", None)
        if adapter and adapter.name.lower() == "godot":
            self._run_explicit("stop godot")
        else:
            self.sim_output.setHtml("<p>Stop is not yet exposed as a named UI command for this adapter.</p>")

    def _run_explicit(self, command: str) -> None:
        self._pending_text = command
        self._set_busy(True)
        self.runner.run(self.orchestrator.approve, command)

    def _refresh_simulator(self) -> None:
        if not hasattr(self, "sim_output"):
            return
        adapter = getattr(self.orchestrator, "adapter", None)
        if not adapter:
            self.sim_output.setHtml("<p>No simulator detected for this project.</p>")
            return
        try:
            observation = self.orchestrator.handle("observe simulator")
            self.sim_output.setHtml(f"<pre>{html.escape(str(observation))}</pre>")
        except Exception as exc:
            self.sim_output.setHtml(f"<p style='color:{DANGER}'>{html.escape(str(exc))}</p>")

    def _git_command(self, command: str) -> None:
        if not self.orchestrator.git.is_repository():
            self.git_output.setHtml("<p>This project is not a Git repository.</p>")
            return
        self._set_busy(False)
        try:
            result = self.orchestrator.handle(command)
            self.git_output.setHtml(f"<pre>{html.escape(str(result))}</pre>")
        except Exception as exc:
            self.git_output.setHtml(f"<p style='color:{DANGER}'>{html.escape(str(exc))}</p>")
        self._refresh_all(refresh_git=False)

    def _refresh_activity(self) -> None:
        if not hasattr(self, "activity"):
            return
        events = getattr(self.orchestrator, "events", [])
        if not events:
            self.activity.setHtml("<p>No agent activity yet.</p>")
            return
        lines = []
        for event in events[-150:]:
            lines.append(f"<p><b>{html.escape(event.type)}</b> &nbsp; <span style='color:{MUTED}'>{html.escape(event.timestamp)}</span><br>{html.escape(str(event.payload))}</p>")
        self.activity.setHtml("".join(lines))
        self.activity.verticalScrollBar().setValue(self.activity.verticalScrollBar().maximum())

    def _refresh_verification(self) -> None:
        if not hasattr(self, "verification"):
            return
        state = getattr(self.orchestrator, "state", None)
        adapter = getattr(self.orchestrator, "adapter", None)
        events = getattr(self.orchestrator, "events", [])
        failures = [e for e in events if e.type.endswith("failed")]
        self.verification.setHtml(
            "<h3>Runtime evidence</h3>"
            f"<p><b>Execution state:</b> {html.escape(str(state))}</p>"
            f"<p><b>Simulator:</b> {html.escape(adapter.name if adapter else 'None')}</p>"
            f"<p><b>Recorded events:</b> {len(events)}</p>"
            f"<p><b>Recorded failures:</b> {len(failures)}</p>"
            "<h3>Evidence rule</h3>"
            "<p>ROX treats command output, simulator observations, tests and measurements as evidence. A model response alone is not proof.</p>"
        )

    def _refresh_all(self, refresh_git: bool = True) -> None:
        self._update_status()
        self._refresh_files()
        self._refresh_activity()
        self._refresh_verification()
        if refresh_git and hasattr(self, "git_output"):
            self._git_command("git status")

    def show_account(self):
        AccountWindow("http://127.0.0.1:8765", self).exec()

    def closeEvent(self, event):
        self.runner.close()
        self.overlay.runner.close()
        event.accept()

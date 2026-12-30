from __future__ import annotations

import html
from pathlib import Path

from PySide6.QtCore import QThread, QObject, Signal, Slot, Qt
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QInputDialog,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
)

from rox.core.extended_tools import install_extended_tools
from rox.core.permissions import PermissionLevel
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
    """Production hardening and full system-control layer for ROX."""

    def __init__(self, *args, **kwargs):
        self._request_thread: QThread | None = None
        self._request_worker: LoxyRequestWorker | None = None
        self._system_tabs: dict[str, int] = {}
        super().__init__(*args, **kwargs)
        self._install_system_tabs()
        self._install_system_controls()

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
        if hasattr(self, "rail"): self.rail.setFixedWidth(self._px(52))
        if hasattr(self, "explorer"): self.explorer.setFixedWidth(self._px(245))
        if hasattr(self, "copilot"): self.copilot.setFixedWidth(self._px(360))
        if hasattr(self, "prompt"): self.prompt.setFixedHeight(self._px(100))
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
        self._append_chat("ROX", f"<span style='color:#f87171'>{html.escape(message)}</span>")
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
        install_extended_tools(self.orchestrator)
        self.overlay.orchestrator = self.orchestrator
        self.project_name.setText(selected_path.name or str(selected_path))
        self._active_file = ""
        self._file_original = ""
        self.editor.clear()
        self.editor_title.setText("No file selected")
        self.save_button.setEnabled(False)
        self._refresh_all()
        self._refresh_system_views()
        self._set_status(f"Project opened: {selected_path.name or selected_path}")

    def _ui_tool(self, name: str, arguments: dict[str, object] | None = None, permission: PermissionLevel = PermissionLevel.READ_ONLY) -> object:
        """Execute an explicitly clicked UI action through the same permission gate as LOXY."""
        previous = self.orchestrator.permissions.level
        self.orchestrator.permissions.set_level(permission)
        try:
            return self.orchestrator._run_registered_tool(name, arguments or {})
        finally:
            self.orchestrator.permissions.set_level(previous)

    def _install_system_tabs(self) -> None:
        tab_parent = self._tab_widgets["Verification"].parentWidget()
        tab_layout = tab_parent.layout()
        if tab_layout is None:
            return
        tabs = {
            "Training": self._training_view(),
            "Models": self._models_view(),
            "Memory": self._memory_view(),
            "Experiments": self._experiments_view(),
            "Settings": self._settings_view(),
        }
        for name, widget in tabs.items():
            index = self.center_stack.addWidget(widget)
            self._system_tabs[name] = index
            button = QPushButton(name)
            button.setCheckable(True)
            button.clicked.connect(lambda checked=False, n=name: self.show_center_tab(n))
            self._tab_widgets[name] = button
            tab_layout.insertWidget(tab_layout.count() - 1, button)

    def show_center_tab(self, name: str) -> None:
        if name in self._system_tabs:
            self.center_stack.setCurrentIndex(self._system_tabs[name])
            for n, button in self._tab_widgets.items():
                button.setChecked(n == name)
            self._refresh_system_views()
            return
        super().show_center_tab(name)

    def _make_panel(self, title: str, description: str) -> tuple[object, QVBoxLayout, QTextBrowser]:
        widget = self._plain_widget()
        layout = widget.layout()
        heading = QLabel(title)
        heading.setStyleSheet(f"font-size:{self._px(20)}px;font-weight:850;color:white;")
        layout.addWidget(heading)
        desc = QLabel(description)
        desc.setObjectName("muted")
        layout.addWidget(desc)
        output = QTextBrowser()
        layout.addWidget(output, 1)
        return widget, layout, output

    def _plain_widget(self):
        from PySide6.QtWidgets import QWidget
        widget = QWidget()
        layout = QVBoxLayout(widget)
        layout.setContentsMargins(self._px(14), self._px(14), self._px(14), self._px(14))
        layout.setSpacing(self._px(8))
        return widget

    def _training_view(self):
        widget, layout, output = self._make_panel("Training", "Inspect persisted training jobs and stop a running job without leaving ROX.")
        self.training_jobs = QListWidget()
        layout.insertWidget(2, self.training_jobs, 1)
        row = QHBoxLayout()
        refresh = QPushButton("Refresh jobs")
        refresh.clicked.connect(self._refresh_training)
        stop = QPushButton("Stop selected")
        stop.clicked.connect(self._stop_selected_training)
        row.addWidget(refresh)
        row.addWidget(stop)
        layout.insertLayout(3, row)
        self.training_output = output
        return widget

    def _models_view(self):
        widget, layout, output = self._make_panel("Models", "Inspect the project model registry and artifact metadata.")
        self.models_output = output
        refresh = QPushButton("Refresh models")
        refresh.clicked.connect(self._refresh_models)
        layout.insertWidget(2, refresh)
        return widget

    def _memory_view(self):
        widget, layout, output = self._make_panel("Memory", "Search the persistent project memory used by ROX and LOXY.")
        row = QHBoxLayout()
        self.memory_query = self._line_edit("Search project memory…")
        search = QPushButton("Search")
        search.clicked.connect(self._search_memory)
        row.addWidget(self.memory_query, 1)
        row.addWidget(search)
        layout.insertLayout(2, row)
        self.memory_output = output
        return widget

    def _experiments_view(self):
        widget, layout, output = self._make_panel("Experiments", "Compare persisted experiment records and their metrics/configuration changes.")
        row = QHBoxLayout()
        self.exp_left = QComboBox()
        self.exp_right = QComboBox()
        compare = QPushButton("Compare")
        compare.clicked.connect(self._compare_experiments)
        row.addWidget(self.exp_left, 1)
        row.addWidget(self.exp_right, 1)
        row.addWidget(compare)
        layout.insertLayout(2, row)
        self.experiments_output = output
        return widget

    def _settings_view(self):
        widget = self._plain_widget()
        layout = widget.layout()
        title = QLabel("Settings")
        title.setStyleSheet(f"font-size:{self._px(20)}px;font-weight:850;color:white;")
        layout.addWidget(title)
        desc = QLabel("Real ROX workspace controls. Changes are applied immediately and persisted where supported.")
        desc.setObjectName("muted")
        layout.addWidget(desc)
        scale_row = QHBoxLayout()
        scale_row.addWidget(QLabel("Workspace scale"))
        self.settings_scale = QComboBox()
        self.settings_scale.addItems(["90%", "100%", "110%"])
        self.settings_scale.setCurrentText(f"{round(self._ui_scale * 100)}%")
        self.settings_scale.currentTextChanged.connect(self._settings_scale_changed)
        scale_row.addWidget(self.settings_scale)
        scale_row.addStretch()
        layout.addLayout(scale_row)
        self.settings_overlay = QCheckBox("Overlay visible")
        self.settings_overlay.setChecked(self.overlay.isVisible())
        self.settings_overlay.toggled.connect(self._settings_overlay_changed)
        layout.addWidget(self.settings_overlay)
        actions = QHBoxLayout()
        refresh = QPushButton("Refresh everything")
        refresh.clicked.connect(self._refresh_all)
        hide_panels = QPushButton("Reset panel layout")
        hide_panels.clicked.connect(self._reset_panels)
        actions.addWidget(refresh)
        actions.addWidget(hide_panels)
        layout.addLayout(actions)
        runtime = QTextBrowser()
        runtime.setHtml("Settings are local to this ROX desktop workspace. Model/provider configuration remains in the runtime environment.")
        layout.addWidget(runtime, 1)
        return widget

    def _install_system_controls(self) -> None:
        # Simulator: add the missing reset/bridge/scene controls next to the existing actions.
        sim_widget = self.sim_output.parentWidget()
        sim_layout = sim_widget.layout() if sim_widget is not None else None
        if sim_layout is not None:
            row = QHBoxLayout()
            for text, fn in (("Reset", self._sim_reset), ("Install bridge", self._sim_bridge), ("Scene", self._sim_scene)):
                button = QPushButton(text)
                button.clicked.connect(fn)
                row.addWidget(button)
            sim_layout.insertLayout(1, row)

        git_widget = self.git_output.parentWidget()
        git_layout = git_widget.layout() if git_widget is not None else None
        if git_layout is not None:
            row = QHBoxLayout()
            commit = QPushButton("Stage + Commit")
            commit.clicked.connect(self._git_commit)
            snapshot = QPushButton("Snapshot")
            snapshot.clicked.connect(self._git_snapshot)
            row.addWidget(commit)
            row.addWidget(snapshot)
            git_layout.insertLayout(1, row)

        verification_widget = self.verification_output.parentWidget()
        verification_layout = verification_widget.layout() if verification_widget is not None else None
        if verification_layout is not None:
            run = QPushButton("Run workspace health check")
            run.clicked.connect(self._run_workspace_health)
            verification_layout.insertWidget(1, run)

        settings_button = next((b for b in self.findChildren(QPushButton) if b.toolTip() == "Settings"), None)
        if settings_button is not None:
            settings_button.clicked.disconnect()
            settings_button.clicked.connect(lambda: self.show_center_tab("Settings"))

        self._install_menu()
        self._refresh_system_views()

    def _install_menu(self) -> None:
        menu = self.menuBar().addMenu("ROX")
        actions = (
            ("Refresh workspace", self._refresh_all),
            ("Settings", lambda: self.show_center_tab("Settings")),
            ("Training", lambda: self.show_center_tab("Training")),
            ("Models", lambda: self.show_center_tab("Models")),
            ("Memory", lambda: self.show_center_tab("Memory")),
            ("Experiments", lambda: self.show_center_tab("Experiments")),
            ("Run health check", self._run_workspace_health),
        )
        for text, callback in actions:
            action = menu.addAction(text)
            action.triggered.connect(callback)

    def _refresh_system_views(self) -> None:
        if hasattr(self, "training_jobs"):
            self._refresh_training()
        if hasattr(self, "models_output"):
            self._refresh_models()
        if hasattr(self, "experiments_output"):
            self._refresh_experiments()

    def _refresh_training(self) -> None:
        self.training_jobs.clear()
        jobs = getattr(self.orchestrator.training, "jobs", {})
        for job_id, job in jobs.items():
            self.training_jobs.addItem(QListWidgetItem(f"{job_id}  •  {job.status}"))
        self.training_output.setHtml(f"<b>{len(jobs)}</b> active/in-memory training job(s). Persisted jobs are stored under .rox/training.")

    def _stop_selected_training(self) -> None:
        item = self.training_jobs.currentItem()
        if item is None:
            self.training_output.setPlainText("Select a training job first.")
            return
        job_id = item.text().split("  •  ", 1)[0].strip()
        try:
            self._ui_tool("training.stop", {"job_id": job_id}, PermissionLevel.EXECUTE)
            self._refresh_training()
            self._set_status(f"Training job stopped: {job_id}")
        except Exception as exc:
            self.training_output.setPlainText(str(exc))
            self._set_status("Training stop failed", error=True)

    def _refresh_models(self) -> None:
        rows = []
        try:
            for model in self.orchestrator.models.list():
                rows.append(f"<b>{html.escape(model.name)}</b>  v{html.escape(model.version)}<br>artifact: {html.escape(model.artifact)}<br>id: {html.escape(model.id)}")
        except Exception as exc:
            rows.append(f"<span style='color:#f87171'>{html.escape(str(exc))}</span>")
        self.models_output.setHtml("<hr>".join(rows) if rows else "No registered models yet.")

    def _search_memory(self) -> None:
        query = self.memory_query.text().strip()
        if not query:
            self.memory_output.setPlainText("Enter a search query.")
            return
        try:
            result = self.orchestrator.memory.search(query, limit=20)
            self.memory_output.setHtml(f"<pre>{html.escape(repr(result))}</pre>")
        except Exception as exc:
            self.memory_output.setPlainText(str(exc))

    def _refresh_experiments(self) -> None:
        self.exp_left.clear()
        self.exp_right.clear()
        root = Path(self.orchestrator.experiments.root)
        ids = sorted(p.stem for p in root.glob("*.json"))
        self.exp_left.addItems(ids)
        self.exp_right.addItems(ids)
        if len(ids) > 1:
            self.exp_right.setCurrentIndex(1)
        self.experiments_output.setHtml(f"<b>{len(ids)}</b> persisted experiment record(s).")

    def _compare_experiments(self) -> None:
        left = self.exp_left.currentText().strip()
        right = self.exp_right.currentText().strip()
        if not left or not right or left == right:
            self.experiments_output.setPlainText("Select two different experiment records.")
            return
        try:
            result = self.orchestrator.experiments.compare(left, right)
            self.experiments_output.setHtml(f"<pre>{html.escape(repr(result))}</pre>")
        except Exception as exc:
            self.experiments_output.setPlainText(str(exc))

    def _sim_reset(self) -> None:
        try:
            result = self._ui_tool("simulator.reset", {}, PermissionLevel.EXECUTE)
            self.sim_output.setHtml(f"<pre>{html.escape(repr(result))}</pre>")
            self._set_status("Simulator reset")
        except Exception as exc:
            self._set_status("Simulator reset failed", error=True)
            self.sim_output.setHtml(f"<span style='color:#f87171'>{html.escape(str(exc))}</span>")

    def _sim_bridge(self) -> None:
        try:
            result = self._ui_tool("simulator.install_bridge", {}, PermissionLevel.MODIFY)
            self.sim_output.setHtml(f"<pre>{html.escape(repr(result))}</pre>")
            self._set_status("Simulator bridge installed")
        except Exception as exc:
            self._set_status("Bridge install failed", error=True)
            self.sim_output.setHtml(f"<span style='color:#f87171'>{html.escape(str(exc))}</span>")

    def _sim_scene(self) -> None:
        try:
            if self.orchestrator.tools.get("scene.list_nodes") is not None:
                result = self._ui_tool("scene.list_nodes", {}, PermissionLevel.READ_ONLY)
            else:
                result = "Scene inspection is not supported by the current simulator adapter."
            self.sim_output.setHtml(f"<pre>{html.escape(repr(result))}</pre>")
        except Exception as exc:
            self.sim_output.setHtml(f"<span style='color:#f87171'>{html.escape(str(exc))}</span>")

    def _git_commit(self) -> None:
        if not self.orchestrator.git.is_repository():
            self.git_output.setPlainText("The selected project is not a Git repository.")
            return
        message, ok = QInputDialog.getText(self, "Commit changes", "Commit message:")
        if not ok or not message.strip():
            return
        try:
            if hasattr(self.orchestrator.git, "stage_all"):
                self.orchestrator.git.stage_all()
            result = self._ui_tool("git.commit", {"message": message.strip()}, PermissionLevel.MODIFY)
            self.git_output.setHtml(f"<pre>{html.escape(str(result))}</pre>")
            self._set_status("Changes committed")
            self._git("git status")
        except Exception as exc:
            self.git_output.setHtml(f"<span style='color:#f87171'>{html.escape(str(exc))}</span>")
            self._set_status("Commit failed", error=True)

    def _git_snapshot(self) -> None:
        try:
            result = self._ui_tool("git.snapshot", {}, PermissionLevel.READ_ONLY)
            self.git_output.setHtml(f"<b>Snapshot:</b><br><code>{html.escape(str(result))}</code>")
        except Exception as exc:
            self.git_output.setPlainText(str(exc))

    def _run_workspace_health(self) -> None:
        checks: list[tuple[str, bool, str]] = []
        try:
            self.orchestrator.project.inspect()
            checks.append(("Project inspection", True, "project context readable"))
        except Exception as exc:
            checks.append(("Project inspection", False, str(exc)))
        try:
            checks.append(("Git repository", self.orchestrator.git.is_repository(), self.orchestrator.git.branch() if self.orchestrator.git.is_repository() else "not a repository"))
        except Exception as exc:
            checks.append(("Git repository", False, str(exc)))
        adapter = getattr(self.orchestrator, "adapter", None)
        if adapter is None:
            checks.append(("Simulator adapter", True, "none detected; project-independent workspace is healthy"))
        else:
            try:
                observation = adapter.observe()
                checks.append(("Simulator adapter", True, repr(observation)))
            except Exception as exc:
                checks.append(("Simulator adapter", False, str(exc)))
        configured = bool(getattr(getattr(self.orchestrator, "cloud_loxy", None), "configured", False))
        checks.append(("LOXY provider", configured, "configured" if configured else "not configured; structured local tools remain available"))
        rows = []
        for name, ok, detail in checks:
            mark = "PASS" if ok else "FAIL"
            rows.append(f"<b>{mark}</b> &nbsp; {html.escape(name)} — {html.escape(detail)}")
        self.verification_output.setHtml("<h3>ROX workspace health</h3>" + "<br>".join(rows))
        self._set_status("Workspace health check completed")

    def _line_edit(self, placeholder: str):
        from PySide6.QtWidgets import QLineEdit
        field = QLineEdit()
        field.setPlaceholderText(placeholder)
        return field

    def _settings_scale_changed(self, value: str) -> None:
        if value:
            self._apply_scale(int(value[:-1]) / 100.0)

    def _settings_overlay_changed(self, visible: bool) -> None:
        if visible != self.overlay.isVisible():
            self.toggle_overlay()

    def _reset_panels(self) -> None:
        self._sidebar_collapsed = False
        self._right_collapsed = False
        self.explorer.show()
        self.copilot.show()
        self._set_status("Panel layout reset")


__all__ = ["HardenedWorkspaceWindow", "LoxyRequestWorker"]

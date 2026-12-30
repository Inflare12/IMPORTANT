from __future__ import annotations

import json
import os
import urllib.request

from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import QCheckBox, QComboBox, QDockWidget, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton, QTextEdit, QVBoxLayout, QWidget

from rox.ai.cloud import CloudLoxyClient
from rox.ai.local_loxy import LocalLoxyClient
from rox.core.execution import ExecutionState
from rox.core.permissions import PermissionLevel


class AgentControlDock(QDockWidget):
    """Persistent control surface for LOXY routing, authentication and agent approvals."""

    FAVORITES = [
        ("LOXY · Cloud", "loxy"),
        ("Local · Qwen3 0.6B", "qwen3:0.6b"),
        ("Claude Opus 5", "anthropic/claude-opus-5"),
        ("Claude Sonnet 5", "anthropic/claude-sonnet-5"),
        ("Gemini 3.1 Pro", "google/gemini-3.1-pro-preview"),
        ("GPT-5.6 Sol", "openai/gpt-5.6-sol"),
    ]

    def __init__(self, workspace, runtime=None):
        super().__init__("AI Control", workspace)
        self.workspace = workspace
        self.runtime = runtime
        self.setObjectName("agentControlDock")
        self.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea | Qt.DockWidgetArea.RightDockWidgetArea)
        panel = QWidget()
        layout = QVBoxLayout(panel)
        title = QLabel("LOXY / MODEL ROUTING")
        title.setStyleSheet("font-weight:900;letter-spacing:1px;")
        layout.addWidget(title)

        key_row = QHBoxLayout()
        self.api_key = QLineEdit()
        self.api_key.setPlaceholderText("Paste ROX API key…")
        self.api_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.api_key.setText(os.getenv("ROX_API_KEY", ""))
        save_key = QPushButton("Use key")
        save_key.clicked.connect(self._apply_api_key)
        key_row.addWidget(self.api_key, 1)
        key_row.addWidget(save_key)
        layout.addLayout(key_row)
        hint = QLabel("Key stays in this ROX process; it is sent only to the configured LOXY API over HTTPS.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color:#8b98a9;font-size:11px;")
        layout.addWidget(hint)

        self.model = QComboBox()
        for label, value in self.FAVORITES:
            self.model.addItem(label, value)
        self.model.addItem("Custom / Gateway model…", "")
        self.model.currentIndexChanged.connect(self._model_changed)
        layout.addWidget(self.model)

        row = QHBoxLayout()
        refresh = QPushButton("Refresh models")
        refresh.clicked.connect(self.refresh_models)
        row.addWidget(refresh)
        self.backend = QLabel("Cloud LOXY")
        self.backend.setStyleSheet("color:#22d3ee;font-weight:700;")
        row.addWidget(self.backend)
        layout.addLayout(row)

        form = QFormLayout()
        self.auto_safe = QCheckBox("Auto-approve file edits")
        self.auto_safe.setChecked(True)
        form.addRow(self.auto_safe)
        layout.addLayout(form)
        self.plan_label = QLabel("No pending plan")
        self.plan_label.setWordWrap(True)
        layout.addWidget(self.plan_label)

        actions = QHBoxLayout()
        self.approve = QPushButton("Approve")
        self.approve.setEnabled(False)
        self.approve.clicked.connect(self.approve_plan)
        self.reject = QPushButton("Reject")
        self.reject.setEnabled(False)
        self.reject.clicked.connect(self.reject_plan)
        actions.addWidget(self.approve)
        actions.addWidget(self.reject)
        layout.addLayout(actions)

        self.output = QTextEdit()
        self.output.setReadOnly(True)
        self.output.setMaximumHeight(120)
        self.output.setPlaceholderText("Model and agent events…")
        layout.addWidget(self.output)
        layout.addStretch(1)
        self.setWidget(panel)
        self.setMinimumWidth(340)

        self._timer = QTimer(self)
        self._timer.timeout.connect(self._poll)
        self._timer.start(350)
        if os.getenv("ROX_USE_LOCAL_LOXY", "0").strip().lower() in {"1", "true", "yes", "on"}:
            self.model.setCurrentIndex(1)
            self._model_changed(1)
        else:
            self.model.setCurrentIndex(0)
            self._model_changed(0)
        QTimer.singleShot(0, self.refresh_models)

    def _apply_api_key(self) -> None:
        key = self.api_key.text().strip()
        client = self.workspace.orchestrator.cloud_loxy
        if not isinstance(client, CloudLoxyClient):
            client = CloudLoxyClient()
            self.workspace.orchestrator.cloud_loxy = client
        client.set_api_key(key)
        self.backend.setText("Cloud LOXY · authenticated" if key else "Cloud LOXY · no key")
        self.output.append("LOXY API key applied to this session.")

    def _model_changed(self, index: int) -> None:
        value = str(self.model.itemData(index) or "").strip()
        if not value:
            return
        os.environ["ROX_SELECTED_MODEL"] = value
        if value.startswith("qwen"):
            self.workspace.orchestrator.cloud_loxy = LocalLoxyClient()
            self.backend.setText("Local LOXY")
        else:
            client = self.workspace.orchestrator.cloud_loxy
            if isinstance(client, CloudLoxyClient):
                client.set_model(value)
            else:
                client = CloudLoxyClient(api_key=os.getenv("ROX_API_KEY", ""))
                client.set_model(value)
                self.workspace.orchestrator.cloud_loxy = client
            self.backend.setText("Cloud LOXY" if value == "loxy" else "AI Gateway")
        self.output.append(f"Model → {value}")

    def refresh_models(self) -> None:
        if os.getenv("ROX_USE_LOCAL_LOXY", "0").strip().lower() in {"1", "true", "yes", "on"}:
            self.output.append("Local LOXY mode enabled; cloud model catalog skipped.")
            return
        try:
            req = urllib.request.Request("https://ai-gateway.vercel.sh/v1/models", method="GET")
            with urllib.request.urlopen(req, timeout=8) as response:
                data = json.loads(response.read().decode("utf-8"))
            existing = {str(self.model.itemData(i)) for i in range(self.model.count())}
            added = 0
            for item in data.get("data", []):
                model_id = str(item.get("id", ""))
                if not model_id or model_id in existing or str(item.get("type", "language")) != "language":
                    continue
                self.model.insertItem(max(0, self.model.count() - 1), str(item.get("name") or model_id), model_id)
                existing.add(model_id)
                added += 1
                if added >= 60:
                    break
            self.output.append(f"Gateway model catalog refreshed ({len(existing) - 1} models visible).")
        except Exception as exc:
            self.output.append(f"Model catalog unavailable: {exc}")

    def _poll(self) -> None:
        plan = getattr(self.workspace.orchestrator, "pending_plan", None)
        if plan is None:
            self.plan_label.setText("No pending plan")
            self.approve.setEnabled(False)
            self.reject.setEnabled(False)
            return
        permissions = [step.permission for step in plan.steps]
        rank = {PermissionLevel.READ_ONLY: 0, PermissionLevel.MODIFY: 1, PermissionLevel.EXECUTE: 2, PermissionLevel.HIGH_RISK: 3}
        high = max(permissions, key=lambda p: rank[p]) if permissions else PermissionLevel.READ_ONLY
        self.plan_label.setText(f"Pending: {plan.goal}\n{len(plan.steps)} step(s) · {high.value}")
        self.approve.setEnabled(True)
        self.reject.setEnabled(True)
        if self.auto_safe.isChecked() and high is PermissionLevel.MODIFY:
            self.approve_plan()

    def approve_plan(self) -> None:
        if getattr(self.workspace.orchestrator, "pending_plan", None) is None:
            return
        result = self.workspace.orchestrator.approve("")
        self.workspace._append_chat("ROX", result)
        self.workspace._set_status("Agent plan executed")
        self.output.append("Approved and executed plan.")

    def reject_plan(self) -> None:
        self.workspace.orchestrator.pending_plan = None
        self.workspace.orchestrator.state = ExecutionState.IDLE
        self.workspace._set_status("Agent plan rejected")
        self.output.append("Rejected pending plan.")

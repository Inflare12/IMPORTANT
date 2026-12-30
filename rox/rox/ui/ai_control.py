from __future__ import annotations

import os

from PySide6.QtCore import QTimer, Qt
from PySide6.QtWidgets import (
    QComboBox, QDockWidget, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QTextEdit, QVBoxLayout, QWidget,
)

from rox.ai.cloud import CloudLoxyClient
from rox.ai.credentials import CredentialStore
from rox.ai.escalation import PROFILES
from rox.core.execution import ExecutionState
from rox.core.permissions import PermissionLevel


class AIControlDock(QDockWidget):
    """Single AI control surface: LOXY first, then user-selected heavy model."""

    def __init__(self, workspace, runtime=None):
        super().__init__("AI Control", workspace)
        self.workspace = workspace
        self.runtime = runtime
        self.credentials = CredentialStore()
        self.setObjectName("aiControlDock")
        self.setAllowedAreas(Qt.DockWidgetArea.LeftDockWidgetArea | Qt.DockWidgetArea.RightDockWidgetArea)

        panel = QWidget()
        layout = QVBoxLayout(panel)
        title = QLabel("ROX AI ROUTING")
        title.setStyleSheet("font-weight:900;letter-spacing:1px;")
        layout.addWidget(title)
        self.status = QLabel("LOXY → Heavy model")
        self.status.setStyleSheet("color:#22d3ee;font-weight:700;")
        layout.addWidget(self.status)

        form = QFormLayout()
        self.rox_key = QLineEdit()
        self.rox_key.setPlaceholderText("ROX API key (LOXY)")
        self.rox_key.setEchoMode(QLineEdit.EchoMode.Password)
        self.rox_key.setText(os.getenv("ROX_API_KEY", ""))
        form.addRow("LOXY key", self.rox_key)

        self.profile = QComboBox()
        for item in PROFILES:
            self.profile.addItem(item.label, item.id)
        form.addRow("Heavy model", self.profile)

        self.provider_key = QLineEdit()
        self.provider_key.setPlaceholderText("Provider API key")
        self.provider_key.setEchoMode(QLineEdit.EchoMode.Password)
        form.addRow("Heavy key", self.provider_key)
        layout.addLayout(form)

        actions = QHBoxLayout()
        save = QPushButton("Save AI settings")
        save.clicked.connect(self.save_settings)
        actions.addWidget(save)
        refresh = QPushButton("Refresh")
        refresh.clicked.connect(self.refresh_status)
        actions.addWidget(refresh)
        layout.addLayout(actions)

        hint = QLabel(
            "Every request is triaged by LOXY first. Intensive requests are escalated to the selected model. "
            "Provider keys stay in the OS credential vault and are never sent to LOXY."
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("color:#8b98a9;font-size:11px;")
        layout.addWidget(hint)

        self.plan_label = QLabel("No pending plan")
        self.plan_label.setWordWrap(True)
        layout.addWidget(self.plan_label)
        actions2 = QHBoxLayout()
        self.approve = QPushButton("Approve")
        self.approve.setEnabled(False)
        self.approve.clicked.connect(self.approve_plan)
        self.reject = QPushButton("Reject")
        self.reject.setEnabled(False)
        self.reject.clicked.connect(self.reject_plan)
        actions2.addWidget(self.approve)
        actions2.addWidget(self.reject)
        layout.addLayout(actions2)

        self.output = QTextEdit()
        self.output.setReadOnly(True)
        self.output.setMaximumHeight(150)
        layout.addWidget(self.output)
        layout.addStretch(1)
        self.setWidget(panel)
        self.setMinimumWidth(390)

        self.profile.currentIndexChanged.connect(self._profile_changed)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._poll)
        self._timer.start(350)
        self._select_saved_profile()
        self.refresh_status()

    def _client(self) -> CloudLoxyClient:
        client = self.workspace.orchestrator.cloud_loxy
        if not isinstance(client, CloudLoxyClient):
            client = CloudLoxyClient()
            self.workspace.orchestrator.cloud_loxy = client
        return client

    def _select_saved_profile(self) -> None:
        selected = os.getenv("ROX_SECONDARY_PROFILE", "gateway-gemini")
        for index in range(self.profile.count()):
            if str(self.profile.itemData(index)) == selected:
                self.profile.setCurrentIndex(index)
                break
        self._load_profile_key()

    def _load_profile_key(self) -> None:
        profile = self._client().secondary_profile
        self.provider_key.setText(self.credentials.get(profile.key_name))

    def _profile_changed(self, index: int) -> None:
        profile_id = str(self.profile.itemData(index) or "")
        if not profile_id:
            return
        try:
            self._client().set_secondary_profile(profile_id)
            self._load_profile_key()
            self.output.append(f"Heavy model → {self.profile.currentText()}")
            self.refresh_status()
        except Exception as exc:
            self.output.append(f"Model selection failed: {exc}")

    def save_settings(self) -> None:
        client = self._client()
        client.set_api_key(self.rox_key.text())
        profile = client.secondary_profile
        client.set_secondary_key(profile.provider, self.provider_key.text())
        self.refresh_status()
        self.output.append("AI settings saved to the local OS credential store.")

    def refresh_status(self) -> None:
        client = self._client()
        profile = client.secondary_profile
        self.status.setText(
            f"LOXY {'●' if client.configured else '○'} → {profile.label} "
            f"{'●' if client.secondary_configured() else '○'}"
        )
        self.output.append(f"Route: LOXY triage → {profile.label}")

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

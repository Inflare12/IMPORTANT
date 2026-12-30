from __future__ import annotations
import json
from urllib.request import Request,urlopen
from PySide6.QtWidgets import QDialog,QFormLayout,QHBoxLayout,QLabel,QLineEdit,QPushButton,QVBoxLayout
from rox.ui.theme import ACCENT,MUTED

class AccountWindow(QDialog):
    def __init__(self,api_url:str,parent=None):
        super().__init__(parent); self.api_url=api_url.rstrip("/"); self.token=""; self.setWindowTitle("ROX Account"); self.resize(460,300)
        layout=QVBoxLayout(self); layout.setContentsMargins(24,24,24,24)
        title=QLabel("Your ROX account"); title.setStyleSheet("font-size:22px;font-weight:800;"); layout.addWidget(title)
        sub=QLabel("Sign in to sync your plan and ROX cloud credits."); sub.setStyleSheet(f"color:{MUTED};"); layout.addWidget(sub); layout.addSpacing(12)
        form=QFormLayout(); self.email=QLineEdit(); self.email.setPlaceholderText("you@example.com"); self.password=QLineEdit(); self.password.setPlaceholderText("Password"); self.password.setEchoMode(QLineEdit.EchoMode.Password); form.addRow("Email",self.email); form.addRow("Password",self.password); layout.addLayout(form)
        row=QHBoxLayout(); login=QPushButton("Sign in"); register=QPushButton("Create account"); login.setStyleSheet(f"QPushButton{{background:{ACCENT};border:0;font-weight:700;}}"); login.clicked.connect(lambda:self._auth("/v1/auth/login")); register.clicked.connect(lambda:self._auth("/v1/auth/register")); row.addWidget(login); row.addWidget(register); layout.addLayout(row)
        self.info=QLabel("Not signed in."); self.info.setStyleSheet(f"color:{MUTED};"); layout.addWidget(self.info); layout.addStretch()
    def _auth(self,path:str):
        if not self.email.text().strip() or not self.password.text(): self.info.setText("Enter an email and password first."); return
        payload=json.dumps({"email":self.email.text().strip(),"password":self.password.text()}).encode()
        try:
            req=Request(self.api_url+path,data=payload,headers={"Content-Type":"application/json"})
            with urlopen(req,timeout=10) as response: data=json.loads(response.read().decode())
            self.token=data["token"]; self.refresh()
        except Exception as exc: self.info.setText(f"Account error: {exc}")
    def refresh(self):
        try:
            req=Request(self.api_url+"/v1/account",headers={"Authorization":"Bearer "+self.token})
            with urlopen(req,timeout=10) as response: data=json.loads(response.read().decode())
            ent=data["entitlements"]; self.info.setText(f"Signed in  •  {ent.get('name',ent.get('plan'))}  •  {data['credits']} ROX Credits")
        except Exception as exc: self.info.setText(f"Account refresh failed: {exc}")

from __future__ import annotations

import os
import smtplib
from email.message import EmailMessage
from urllib.parse import quote


class EmailService:
    """Optional SMTP delivery for account verification and password reset."""

    def __init__(self) -> None:
        self.host = os.getenv("ROX_SMTP_HOST", "").strip()
        self.port = int(os.getenv("ROX_SMTP_PORT", "587"))
        self.username = os.getenv("ROX_SMTP_USERNAME", "").strip()
        self.password = os.getenv("ROX_SMTP_PASSWORD", "")
        self.sender = os.getenv("ROX_EMAIL_FROM", self.username).strip()
        self.public_url = os.getenv("ROX_PUBLIC_URL", "").rstrip("/")

    @property
    def configured(self) -> bool:
        return bool(self.host and self.sender and self.public_url)

    def _send(self, recipient: str, subject: str, text: str) -> bool:
        if not self.configured:
            return False
        message = EmailMessage()
        message["From"] = self.sender
        message["To"] = recipient
        message["Subject"] = subject
        message.set_content(text)
        with smtplib.SMTP(self.host, self.port, timeout=15) as smtp:
            smtp.ehlo()
            if self.port == 587:
                smtp.starttls()
                smtp.ehlo()
            if self.username:
                smtp.login(self.username, self.password)
            smtp.send_message(message)
        return True

    def send_verification(self, recipient: str, token: str) -> bool:
        url = f"{self.public_url}/verify-email.html?token={quote(token)}"
        return self._send(
            recipient,
            "Verify your ROX account",
            f"Welcome to ROX. Verify your email address by opening:\n\n{url}\n\nThis link is single-use.",
        )

    def send_password_reset(self, recipient: str, token: str) -> bool:
        url = f"{self.public_url}/reset-password.html?token={quote(token)}"
        return self._send(
            recipient,
            "Reset your ROX password",
            f"A ROX password reset was requested for this account. Open:\n\n{url}\n\nThe link expires in one hour. If you did not request this, ignore this message.",
        )

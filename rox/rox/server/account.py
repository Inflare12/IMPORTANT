from __future__ import annotations

import hashlib
import os
import re
import sqlite3
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from rox.core.security import hash_password, new_token, verify_password
from rox.server.email import EmailService
from rox.server.store import AccountStore

_EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
MIN_PASSWORD_LENGTH = 12


class AccountService:
    def __init__(self, store: AccountStore):
        self.store = store
        self.email = EmailService()

    @staticmethod
    def _normalize_email(email: str) -> str:
        value = email.strip().lower()
        if not _EMAIL_RE.fullmatch(value):
            raise ValueError("A valid email address is required.")
        return value

    @staticmethod
    def _validate_password(password: str) -> None:
        if not isinstance(password, str) or len(password) < MIN_PASSWORD_LENGTH:
            raise ValueError(f"Password must be at least {MIN_PASSWORD_LENGTH} characters long.")

    @staticmethod
    def _debug_auth_tokens_enabled() -> bool:
        # Never expose one-time authentication secrets when the service is explicitly production.
        return (
            os.getenv("ROX_ENV", "production").strip().lower() not in {"prod", "production"}
            and os.getenv("ROX_DEBUG_AUTH_TOKENS", "false").lower() == "true"
        )

    def register(self, email: str, password: str) -> str:
        email = self._normalize_email(email)
        self._validate_password(password)
        salt, digest = hash_password(password)
        uid = uuid4().hex
        verification_token = new_token()
        now = datetime.now(timezone.utc)
        verification_expires = (now + timedelta(hours=24)).isoformat()
        with self.store.lock, self.store.connect() as db:
            try:
                db.execute(
                    """INSERT INTO users (
                        id,email,password_salt,password_hash,created_at,stripe_customer_id,
                        email_verified,email_verification_token,email_verification_expires,
                        password_reset_token,password_reset_expires
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                    (uid, email, salt, digest, now.isoformat(), None, 0, verification_token,
                     verification_expires, None, None),
                )
                db.execute("INSERT INTO credit_balances(user_id,balance,version) VALUES(?,?,?)", (uid, 1000, 0))
                db.execute(
                    "INSERT INTO subscriptions(id,user_id,plan_id,status,provider_ref,updated_at) VALUES(?,?,?,?,?,?)",
                    (uuid4().hex, uid, "free", "active", None, now.isoformat()),
                )
                db.commit()
            except sqlite3.IntegrityError as exc:
                raise ValueError("An account with that email already exists.") from exc
        self._deliver_verification(email, verification_token)
        return self.create_session(uid)

    def _deliver_verification(self, email: str, token: str) -> bool:
        try:
            return self.email.send_verification(email, token)
        except Exception:
            return False

    def resend_verification(self, email: str) -> bool:
        email = self._normalize_email(email)
        token = new_token()
        expires = (datetime.now(timezone.utc) + timedelta(hours=24)).isoformat()
        with self.store.lock, self.store.connect() as db:
            row = db.execute("SELECT id,email_verified FROM users WHERE email=?", (email,)).fetchone()
            if not row or row["email_verified"]:
                return False
            db.execute(
                "UPDATE users SET email_verification_token=?,email_verification_expires=? WHERE id=?",
                (token, expires, row["id"]),
            )
            db.commit()
        return self._deliver_verification(email, token)

    def verify_email(self, token: str) -> bool:
        with self.store.lock, self.store.connect() as db:
            row = db.execute(
                "SELECT id,email_verification_expires FROM users WHERE email_verification_token=?",
                (token,),
            ).fetchone()
            if not row:
                return False
            if row["email_verification_expires"] and datetime.fromisoformat(row["email_verification_expires"]) <= datetime.now(timezone.utc):
                db.execute("UPDATE users SET email_verification_token=NULL,email_verification_expires=NULL WHERE id=?", (row["id"],))
                db.commit()
                return False
            db.execute("UPDATE users SET email_verified=1,email_verification_token=NULL,email_verification_expires=NULL WHERE id=?", (row["id"],))
            db.commit()
        return True

    def is_email_verified(self, user_id: str) -> bool:
        with self.store.connect() as db:
            row = db.execute("SELECT email_verified FROM users WHERE id=?", (user_id,)).fetchone()
            return bool(row and row["email_verified"])

    def login(self, email: str, password: str) -> str:
        email = self._normalize_email(email)
        with self.store.connect() as db:
            row = db.execute("SELECT id,password_salt,password_hash,email_verified FROM users WHERE email=?", (email,)).fetchone()
        if row is None or not verify_password(password, row["password_salt"], row["password_hash"]):
            raise ValueError("Invalid email or password.")
        if os.getenv("ROX_REQUIRE_EMAIL_VERIFICATION", "true").lower() == "true" and not row["email_verified"]:
            raise PermissionError("Email address must be verified before signing in.")
        return self.create_session(row["id"])

    def create_session(self, user_id: str) -> str:
        token = new_token()
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        expires = (datetime.now(timezone.utc) + timedelta(days=30)).isoformat()
        with self.store.connect() as db:
            db.execute("INSERT INTO sessions VALUES (?,?,?)", (token_hash, user_id, expires))
            db.commit()
        return token

    def user_for_token(self, token: str) -> str | None:
        if not token:
            return None
        digest = hashlib.sha256(token.encode()).hexdigest()
        with self.store.connect() as db:
            row = db.execute("""SELECT s.user_id,s.expires_at,u.email_verified
                               FROM sessions s JOIN users u ON u.id=s.user_id
                               WHERE s.token_hash=?""", (digest,)).fetchone()
        if row is None or datetime.fromisoformat(row["expires_at"]) <= datetime.now(timezone.utc):
            return None
        if os.getenv("ROX_REQUIRE_EMAIL_VERIFICATION", "true").lower() == "true" and not row["email_verified"]:
            return None
        return row["user_id"]

    def delete_account(self, user_id: str) -> None:
        with self.store.lock, self.store.connect() as db:
            for table in ("sessions", "usage_events", "credit_balances", "subscriptions", "project_members", "experiments", "models", "datasets", "evaluations", "deployments", "agent_runs", "audit_events", "projects"):
                db.execute(f"DELETE FROM {table} WHERE user_id=?", (user_id,))
            db.execute("DELETE FROM users WHERE id=?", (user_id,))
            db.commit()

    def logout(self, token: str) -> None:
        if not token:
            return
        digest = hashlib.sha256(token.encode()).hexdigest()
        with self.store.connect() as db:
            db.execute("DELETE FROM sessions WHERE token_hash=?", (digest,))
            db.commit()

    def request_password_reset(self, email: str) -> str | None:
        email = self._normalize_email(email)
        reset_token = new_token()
        expires = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
        with self.store.lock, self.store.connect() as db:
            row = db.execute("SELECT id FROM users WHERE email=?", (email,)).fetchone()
            if not row:
                return None
            db.execute("UPDATE users SET password_reset_token=?,password_reset_expires=? WHERE id=?", (reset_token, expires, row["id"]))
            db.commit()
        try:
            self.email.send_password_reset(email, reset_token)
        except Exception:
            pass
        return reset_token

    def reset_password(self, token: str, new_password: str) -> bool:
        self._validate_password(new_password)
        with self.store.lock, self.store.connect() as db:
            row = db.execute("SELECT id,password_reset_expires FROM users WHERE password_reset_token=?", (token,)).fetchone()
            if not row:
                return False
            if row["password_reset_expires"] and datetime.fromisoformat(row["password_reset_expires"]) <= datetime.now(timezone.utc):
                db.execute("UPDATE users SET password_reset_token=NULL,password_reset_expires=NULL WHERE id=?", (row["id"],))
                db.commit()
                return False
            salt, digest = hash_password(new_password)
            db.execute("UPDATE users SET password_salt=?,password_hash=?,password_reset_token=NULL,password_reset_expires=NULL WHERE id=?", (salt, digest, row["id"]))
            db.execute("DELETE FROM sessions WHERE user_id=?", (row["id"],))
            db.commit()
            return True

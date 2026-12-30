from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

from rox.core.security import hash_password, new_token, verify_password
from rox.server.store import AccountStore

class AccountService:
    def __init__(self, store: AccountStore):
        self.store = store

    def register(self, email: str, password: str) -> str:
        email = email.strip().lower()
        if "@" not in email:
            raise ValueError("A valid email address is required.")
        salt, digest = hash_password(password)
        uid = uuid4().hex
        now = datetime.now(timezone.utc).isoformat()
        with self.store.lock, self.store.connect() as db:
            try:
                db.execute("INSERT INTO users VALUES (?,?,?,?,?)", (uid,email,salt,digest,now))
                db.execute("INSERT INTO credit_balances VALUES (?,?,?)", (uid,1000,0))
                db.execute("INSERT INTO subscriptions(id,user_id,plan_id,status,provider_ref,updated_at) VALUES(?,?,?,?,?,?)",
                           (uuid4().hex,uid,"free","active",None,now))
                db.commit()
            except sqlite3.IntegrityError as exc:
                raise ValueError("An account with that email already exists.") from exc
        return self.create_session(uid)

    def login(self, email: str, password: str) -> str:
        with self.store.connect() as db:
            row = db.execute("SELECT id,password_salt,password_hash FROM users WHERE email=?",(email.strip().lower(),)).fetchone()
        if row is None or not verify_password(password,row["password_salt"],row["password_hash"]):
            raise ValueError("Invalid email or password.")
        return self.create_session(row["id"])

    def create_session(self, user_id: str) -> str:
        token = new_token()
        token_hash = hashlib.sha256(token.encode()).hexdigest()
        expires = (datetime.now(timezone.utc)+timedelta(days=30)).isoformat()
        with self.store.connect() as db:
            db.execute("INSERT INTO sessions VALUES (?,?,?)",(token_hash,user_id,expires))
            db.commit()
        return token

    def user_for_token(self, token: str) -> str | None:
        digest = hashlib.sha256(token.encode()).hexdigest()
        with self.store.connect() as db:
            row=db.execute("SELECT user_id,expires_at FROM sessions WHERE token_hash=?",(digest,)).fetchone()
        if row is None or datetime.fromisoformat(row["expires_at"]) <= datetime.now(timezone.utc):
            return None
        return row["user_id"]

    def delete_account(self, user_id: str) -> None:
        with self.store.lock, self.store.connect() as db:
            db.execute("DELETE FROM users WHERE id=?", (user_id,))
            db.commit()

    def logout(self, token: str) -> None:
        digest=hashlib.sha256(token.encode()).hexdigest()
        with self.store.connect() as db:
            db.execute("DELETE FROM sessions WHERE token_hash=?",(digest,))
            db.commit()

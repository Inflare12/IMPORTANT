from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from uuid import uuid4

from rox.server.store import AccountStore


class UsageLedger:
    def __init__(self, store: AccountStore):
        self.store = store

    def authorize(self, user_id: str, estimated_credits: int) -> str:
        if estimated_credits < 0:
            raise ValueError("Estimated usage cannot be negative.")
        request_id = uuid4().hex
        with self.store.lock, self.store.connect() as db:
            row = db.execute("SELECT balance FROM credit_balances WHERE user_id=?", (user_id,)).fetchone()
            if row is None or row["balance"] < estimated_credits:
                raise PermissionError("Insufficient ROX Credits.")
        return request_id

    def record(self, user_id: str, request_id: str, model: str, input_tokens: int,
               output_tokens: int, cached_tokens: int, tool_calls: int, credits: int,
               metadata: dict) -> None:
        if not request_id:
            raise ValueError("Request ID is required.")
        values = (input_tokens, output_tokens, cached_tokens, tool_calls, credits)
        if any(int(value) < 0 for value in values):
            raise ValueError("Usage values cannot be negative.")
        now = datetime.now(timezone.utc).isoformat()
        with self.store.lock, self.store.connect() as db:
            try:
                db.execute(
                    "INSERT INTO usage_events (id,user_id,request_id,model,input_tokens,output_tokens,cached_tokens,tool_calls,estimated_cost,created_at,metadata_json) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (uuid4().hex, user_id, request_id, model, input_tokens, output_tokens, cached_tokens,
                     tool_calls, float(credits), now, json.dumps(metadata or {}, sort_keys=True)),
                )
            except sqlite3.IntegrityError as exc:
                raise ValueError("Usage event already recorded or invalid.") from exc
            cur = db.execute(
                "UPDATE credit_balances SET balance=balance-?,version=version+1 WHERE user_id=? AND balance>=?",
                (credits, user_id, credits),
            )
            if cur.rowcount != 1:
                db.rollback()
                raise PermissionError("Credit balance changed before settlement.")
            db.commit()

    def balance(self, user_id: str) -> int:
        with self.store.connect() as db:
            row = db.execute("SELECT balance FROM credit_balances WHERE user_id=?", (user_id,)).fetchone()
        return int(row["balance"]) if row else 0

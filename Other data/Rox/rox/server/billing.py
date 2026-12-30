from __future__ import annotations

import json
from datetime import datetime, timezone
from rox.core.security import sign_payload
from rox.server.store import AccountStore

class BillingWebhookService:
    """Provider-neutral billing state reconciler.

    A production provider sends signed events here; the backend, not the desktop,
    is authoritative for subscription state.
    """
    def __init__(self, store: AccountStore, secret: bytes):
        self.store=store
        self.secret=secret

    def verify(self, raw: bytes, signature: str) -> bool:
        return sign_payload(raw,self.secret)==signature

    def apply(self, raw: bytes, signature: str) -> None:
        if not self.verify(raw,signature):
            raise PermissionError("Invalid billing webhook signature.")
        event=json.loads(raw.decode("utf-8"))
        event_id=str(event.get("id",""))
        if not event_id:
            raise ValueError("Billing event id is required.")
        now=datetime.now(timezone.utc).isoformat()
        user_id=str(event.get("user_id",""))
        plan_id=str(event.get("plan_id","free"))
        status=str(event.get("status","active"))
        provider_ref=str(event.get("provider_ref",event_id))
        with self.store.lock,self.store.connect() as db:
            # Provider references are unique, making retries idempotent.
            exists=db.execute("SELECT 1 FROM subscriptions WHERE provider_ref=?",(provider_ref,)).fetchone()
            if exists:
                return
            db.execute(
                "INSERT INTO subscriptions(id,user_id,plan_id,status,provider_ref,updated_at) VALUES(?,?,?,?,?,?)",
                (event_id,user_id,plan_id,status,provider_ref,now)
            )
            db.commit()

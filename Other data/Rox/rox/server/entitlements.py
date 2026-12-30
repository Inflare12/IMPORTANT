from __future__ import annotations

from rox.server.store import AccountStore

class EntitlementService:
    def __init__(self, store: AccountStore):
        self.store=store

    def get(self,user_id: str) -> dict:
        with self.store.connect() as db:
            row=db.execute("""SELECT p.id,p.name,p.monthly_credits,p.features_json,s.status
                              FROM subscriptions s JOIN plans p ON p.id=s.plan_id
                              WHERE s.user_id=? ORDER BY s.updated_at DESC LIMIT 1""",(user_id,)).fetchone()
        if not row:
            return {"plan":"free","status":"active","credits":0,"features":{}}
        import json
        return {"plan":row["id"],"name":row["name"],"status":row["status"],
                "monthly_credits":row["monthly_credits"],"features":json.loads(row["features_json"])}

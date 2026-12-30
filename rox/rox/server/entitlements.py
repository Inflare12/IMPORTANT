from __future__ import annotations

import json

from rox.server.store import AccountStore


ACTIVE_STATUSES = {"active", "trialing", "past_due"}


class EntitlementService:
    def __init__(self, store: AccountStore):
        self.store = store

    def get(self, user_id: str) -> dict:
        with self.store.connect() as db:
            row = db.execute(
                """SELECT p.id,p.name,p.monthly_credits,p.features_json,s.status
                   FROM subscriptions s JOIN plans p ON p.id=s.plan_id
                   WHERE s.user_id=? AND s.status IN ('active','trialing','past_due')
                   ORDER BY CASE s.status WHEN 'active' THEN 0 WHEN 'trialing' THEN 1 ELSE 2 END,
                            s.updated_at DESC LIMIT 1""",
                (user_id,),
            ).fetchone()
        if not row:
            return {
                "plan": "free",
                "name": "Free",
                "status": "active",
                "monthly_credits": 1000,
                "features": {"agent": True, "cloud": False},
            }
        return {
            "plan": row["id"],
            "name": row["name"],
            "status": row["status"],
            "monthly_credits": row["monthly_credits"],
            "features": json.loads(row["features_json"]),
        }

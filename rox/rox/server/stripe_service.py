from __future__ import annotations

import os
from typing import Any

from rox.server.store import AccountStore

try:
    import stripe
except ImportError:  # pragma: no cover
    stripe = None


class StripeService:
    """Stripe integration for checkout and subscription lifecycle management."""

    PRICE_ENV = {"pro": "STRIPE_PRICE_PRO", "team": "STRIPE_PRICE_TEAM", "enterprise": "STRIPE_PRICE_ENTERPRISE"}

    def __init__(self, store: AccountStore, api_key: str | None = None):
        self.store = store
        if stripe is None:
            raise RuntimeError("stripe package is not installed. Install with: pip install stripe")
        self.api_key = api_key or os.getenv("STRIPE_SECRET_KEY")
        if not self.api_key:
            raise RuntimeError("STRIPE_SECRET_KEY environment variable is required")
        stripe.api_key = self.api_key

    @classmethod
    def price_id(cls, plan_id: str) -> str | None:
        env_name = cls.PRICE_ENV.get(plan_id)
        return os.getenv(env_name) if env_name else None

    def create_checkout_session(self, user_id: str, plan_id: str, success_url: str, cancel_url: str) -> dict[str, Any]:
        if plan_id not in self.PRICE_ENV:
            raise ValueError("A paid plan is required for checkout")
        price_id = self.price_id(plan_id)
        if not price_id:
            raise ValueError(f"No Stripe price ID configured for plan: {plan_id}")
        with self.store.connect() as db:
            user = db.execute("SELECT id,email,stripe_customer_id FROM users WHERE id=?", (user_id,)).fetchone()
            if not user:
                raise ValueError("User not found")
        kwargs: dict[str, Any] = {
            "payment_method_types": ["card"],
            "mode": "subscription",
            "line_items": [{"price": price_id, "quantity": 1}],
            "metadata": {"user_id": user_id, "plan_id": plan_id},
            "subscription_data": {"metadata": {"user_id": user_id, "plan_id": plan_id}},
            "success_url": success_url,
            "cancel_url": cancel_url,
            "allow_promotion_codes": True,
        }
        if user["stripe_customer_id"]:
            kwargs["customer"] = user["stripe_customer_id"]
        else:
            kwargs["customer_email"] = user["email"]
        session = stripe.checkout.Session.create(**kwargs)
        return {"checkout_url": session.url, "session_id": session.id}

    def create_customer_portal_session(self, user_id: str, return_url: str) -> dict[str, Any]:
        if not return_url:
            raise ValueError("return_url is required")
        session = stripe.billing_portal.Session.create(customer=self._get_or_create_customer(user_id), return_url=return_url)
        return {"portal_url": session.url}

    def _get_or_create_customer(self, user_id: str) -> str:
        with self.store.connect() as db:
            row = db.execute("SELECT stripe_customer_id,email FROM users WHERE id=?", (user_id,)).fetchone()
            if not row:
                raise ValueError("User not found")
            if row["stripe_customer_id"]:
                return row["stripe_customer_id"]
            email = row["email"]
        customer = stripe.Customer.create(email=email, metadata={"user_id": user_id})
        with self.store.connect() as db:
            db.execute("UPDATE users SET stripe_customer_id=? WHERE id=?", (customer.id, user_id))
            db.commit()
        return customer.id

    def _existing_customer(self, user_id: str) -> str | None:
        with self.store.connect() as db:
            row = db.execute("SELECT stripe_customer_id FROM users WHERE id=?", (user_id,)).fetchone()
        if not row:
            raise ValueError("User not found")
        return row["stripe_customer_id"]

    def _active_subscription(self, user_id: str):
        customer_id = self._existing_customer(user_id)
        if not customer_id:
            return None
        subscriptions = stripe.Subscription.list(customer=customer_id, status="all", limit=10)
        active_statuses = {"active", "trialing", "past_due", "unpaid"}
        return next((s for s in subscriptions.data if s.status in active_statuses), None)

    def get_subscription_status(self, user_id: str) -> dict[str, Any]:
        subscription = self._active_subscription(user_id)
        if subscription is None:
            return {"active": False, "plan": "free", "plan_id": "free", "status": "free"}
        plan_id = subscription.metadata.get("plan_id")
        if not plan_id:
            for candidate in self.PRICE_ENV:
                price_id = self.price_id(candidate)
                if price_id and any(getattr(item.price, "id", None) == price_id for item in subscription.items.data):
                    plan_id = candidate
                    break
        return {"active": True, "subscription_id": subscription.id, "plan_id": plan_id or "unknown", "status": subscription.status, "current_period_end": subscription.current_period_end, "cancel_at_period_end": subscription.cancel_at_period_end}

    def change_subscription_plan(self, user_id: str, plan_id: str) -> dict[str, Any]:
        price_id = self.price_id(plan_id)
        if not price_id:
            raise ValueError(f"No Stripe price ID configured for plan: {plan_id}")
        subscription = self._active_subscription(user_id)
        if subscription is None:
            raise ValueError("No active subscription found")
        if len(subscription.items.data) != 1:
            raise ValueError("ROX only supports subscriptions with one recurring item")
        item = subscription.items.data[0]
        updated = stripe.Subscription.modify(subscription.id, items=[{"id": item.id, "price": price_id}], proration_behavior="create_prorations", metadata={"user_id": user_id, "plan_id": plan_id})
        return {"subscription_id": updated.id, "plan_id": plan_id, "status": updated.status, "cancel_at_period_end": updated.cancel_at_period_end}

    def cancel_subscription(self, user_id: str, at_period_end: bool = True) -> dict[str, Any]:
        subscription = self._active_subscription(user_id)
        if subscription is None:
            raise ValueError("No active subscription found")
        if at_period_end:
            updated = stripe.Subscription.modify(subscription.id, cancel_at_period_end=True)
        else:
            updated = stripe.Subscription.delete(subscription.id)
        return {"subscription_id": updated.id, "status": updated.status, "cancel_at_period_end": getattr(updated, "cancel_at_period_end", False)}

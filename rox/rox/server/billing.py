from __future__ import annotations

import os
from datetime import datetime, timezone

from rox.server.store import AccountStore

try:
    import stripe
except ImportError:  # pragma: no cover
    stripe = None


class BillingWebhookService:
    """Verify and apply Stripe webhook events exactly once."""

    def __init__(self, store: AccountStore, webhook_secret: str | None = None):
        self.store = store
        self.webhook_secret = webhook_secret or os.getenv("STRIPE_WEBHOOK_SECRET")
        if not self.webhook_secret:
            raise RuntimeError("STRIPE_WEBHOOK_SECRET environment variable is required")

    def verify_stripe_signature(self, raw: bytes, signature: str) -> dict:
        if stripe is None:
            raise RuntimeError("stripe package is not installed")
        if not signature:
            raise PermissionError("Missing Stripe signature")
        try:
            return stripe.Webhook.construct_event(raw, signature, self.webhook_secret)
        except ValueError as exc:
            raise ValueError("Invalid payload") from exc
        except stripe.error.SignatureVerificationError as exc:
            raise PermissionError("Invalid signature") from exc

    def _claim_event(self, event: dict) -> bool:
        event_id = event.get("id")
        event_type = event.get("type", "unknown")
        if not event_id:
            raise ValueError("Stripe event id is required")
        with self.store.lock, self.store.connect() as db:
            if db.execute("SELECT 1 FROM webhook_events WHERE event_id=?", (event_id,)).fetchone():
                return False
            db.execute("INSERT INTO webhook_events(event_id,event_type,processed_at) VALUES(?,?,?)", (event_id, event_type, datetime.now(timezone.utc).isoformat()))
            db.commit()
            return True

    def _release_event(self, event_id: str) -> None:
        with self.store.lock, self.store.connect() as db:
            db.execute("DELETE FROM webhook_events WHERE event_id=?", (event_id,))
            db.commit()

    def handle_checkout_session_completed(self, event: dict) -> None:
        session = event["data"]["object"]
        user_id = session.get("metadata", {}).get("user_id")
        plan_id = session.get("metadata", {}).get("plan_id")
        if not user_id or not plan_id:
            raise ValueError("Missing user_id or plan_id in checkout session metadata")
        customer_id = session.get("customer")
        if customer_id:
            self._update_stripe_customer_id(user_id, customer_id)

    def handle_customer_subscription_created(self, event: dict) -> None:
        self._sync_subscription(event["data"]["object"])

    def handle_customer_subscription_updated(self, event: dict) -> None:
        self._sync_subscription(event["data"]["object"])

    def handle_customer_subscription_deleted(self, event: dict) -> None:
        subscription = event["data"]["object"]
        with self.store.lock, self.store.connect() as db:
            db.execute("UPDATE subscriptions SET status=?,updated_at=? WHERE provider_ref=?", ("cancelled", datetime.now(timezone.utc).isoformat(), subscription["id"]))
            db.commit()

    def handle_invoice_payment_succeeded(self, event: dict) -> None:
        invoice = event["data"]["object"]
        billing_reason = invoice.get("billing_reason")
        if billing_reason not in {"subscription_create", "subscription_cycle"}:
            return
        subscription_id = invoice.get("subscription")
        if not subscription_id:
            raise ValueError("Stripe subscription is missing from subscription invoice")
        with self.store.connect() as db:
            row = db.execute("SELECT user_id,plan_id FROM subscriptions WHERE provider_ref=?", (subscription_id,)).fetchone()
        if not row and stripe is not None:
            try:
                subscription = stripe.Subscription.retrieve(subscription_id)
                self._sync_subscription(subscription)
            except Exception as exc:
                raise RuntimeError("Unable to synchronize Stripe subscription before crediting invoice") from exc
            with self.store.connect() as db:
                row = db.execute("SELECT user_id,plan_id FROM subscriptions WHERE provider_ref=?", (subscription_id,)).fetchone()
        if not row:
            raise ValueError("Stripe subscription is not associated with a ROX account yet")
        with self.store.connect() as db:
            plan = db.execute("SELECT monthly_credits FROM plans WHERE id=?", (row["plan_id"],)).fetchone()
        if not plan:
            raise ValueError(f"Unknown ROX plan: {row['plan_id']}")
        with self.store.lock, self.store.connect() as db:
            if not db.execute("SELECT 1 FROM credit_balances WHERE user_id=?", (row["user_id"],)).fetchone():
                raise ValueError("ROX credit balance is missing for subscription account")
            db.execute("UPDATE credit_balances SET balance=balance+?,version=version+1 WHERE user_id=?", (plan["monthly_credits"], row["user_id"]))
            db.commit()

    @staticmethod
    def _plan_from_subscription(subscription: dict) -> str:
        metadata = subscription.get("metadata") or {}
        plan_id = metadata.get("plan_id")
        if plan_id in {"pro", "team", "enterprise"}:
            return plan_id
        items = subscription.get("items") or {}
        data = items.get("data", []) if isinstance(items, dict) else getattr(items, "data", [])
        if data:
            first = data[0]
            price = first.get("price", {}) if isinstance(first, dict) else getattr(first, "price", {})
            price_id = price.get("id") if isinstance(price, dict) else getattr(price, "id", None)
            for candidate in ("pro", "team", "enterprise"):
                if price_id and price_id == os.getenv(f"STRIPE_PRICE_{candidate.upper()}"):
                    return candidate
        raise ValueError("Stripe subscription uses an unknown ROX plan or price")

    def _sync_subscription(self, subscription: dict) -> None:
        customer_id = subscription.get("customer")
        metadata = subscription.get("metadata") if isinstance(subscription.get("metadata"), dict) else {}
        plan_id = self._plan_from_subscription(subscription)
        status = subscription.get("status", "unknown")
        user_id = metadata.get("user_id")
        with self.store.connect() as db:
            if not user_id and customer_id:
                row = db.execute("SELECT id FROM users WHERE stripe_customer_id=?", (customer_id,)).fetchone()
                user_id = row["id"] if row else None
            if not user_id:
                raise ValueError("Stripe subscription is not associated with a ROX account")
        now = datetime.now(timezone.utc).isoformat()
        with self.store.lock, self.store.connect() as db:
            exists = db.execute("SELECT 1 FROM subscriptions WHERE provider_ref=?", (subscription["id"],)).fetchone()
            if exists:
                db.execute("UPDATE subscriptions SET status=?,plan_id=?,updated_at=? WHERE provider_ref=?", (status, plan_id, now, subscription["id"]))
            else:
                db.execute("INSERT INTO subscriptions(id,user_id,plan_id,status,provider_ref,updated_at) VALUES(?,?,?,?,?,?)", (subscription["id"], user_id, plan_id, status, subscription["id"], now))
            if customer_id:
                db.execute("UPDATE users SET stripe_customer_id=? WHERE id=? AND (stripe_customer_id IS NULL OR stripe_customer_id=?)", (customer_id, user_id, customer_id))
            db.commit()

    def _update_stripe_customer_id(self, user_id: str, customer_id: str) -> None:
        with self.store.lock, self.store.connect() as db:
            db.execute("UPDATE users SET stripe_customer_id=? WHERE id=?", (customer_id, user_id))
            db.commit()

    def apply(self, raw: bytes, signature: str) -> None:
        event = self.verify_stripe_signature(raw, signature)
        event_id = event.get("id")
        if not self._claim_event(event):
            return
        try:
            handlers = {
                "checkout.session.completed": self.handle_checkout_session_completed,
                "customer.subscription.created": self.handle_customer_subscription_created,
                "customer.subscription.updated": self.handle_customer_subscription_updated,
                "customer.subscription.deleted": self.handle_customer_subscription_deleted,
                "invoice.payment_succeeded": self.handle_invoice_payment_succeeded,
            }
            handler = handlers.get(event.get("type"))
            if handler:
                handler(event)
        except Exception:
            if event_id:
                self._release_event(event_id)
            raise

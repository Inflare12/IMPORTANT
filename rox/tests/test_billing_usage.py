from __future__ import annotations

from pathlib import Path

import pytest

from rox.server.billing import BillingWebhookService
from rox.server.entitlements import EntitlementService
from rox.server.migrations import run_migrations
from rox.server.store import AccountStore
from rox.server.usage import UsageLedger


def make_store(tmp_path: Path) -> AccountStore:
    path = tmp_path / "server.db"
    run_migrations(path)
    return AccountStore(path)


def verified_user(store: AccountStore, email: str = "billing@example.com") -> str:
    from rox.server.account import AccountService
    service = AccountService(store)
    service.register(email, "correct-horse-battery-staple")
    with store.connect() as db:
        row = db.execute("SELECT id,email_verification_token FROM users WHERE email=?", (email,)).fetchone()
    assert service.verify_email(row["email_verification_token"])
    return row["id"]


def test_usage_settlement_is_atomic_and_never_negative(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    user_id = verified_user(store)
    usage = UsageLedger(store)
    request_id = usage.authorize(user_id, 50)
    usage.record(user_id, request_id, "test-model", 10, 20, 0, 1, 50, {})
    assert usage.balance(user_id) == 950
    with pytest.raises(ValueError):
        usage.record(user_id, request_id, "test-model", 1, 1, 0, 0, 1, {})
    with pytest.raises(PermissionError):
        usage.record(user_id, "another", "test-model", 1, 1, 0, 0, 2000, {})
    assert usage.balance(user_id) == 950


def test_cancelled_subscription_does_not_grant_paid_entitlements(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    user_id = verified_user(store, "entitlement@example.com")
    with store.connect() as db:
        db.execute("INSERT INTO subscriptions(id,user_id,plan_id,status,provider_ref,updated_at) VALUES(?,?,?,?,?,?)", ("paid-sub", user_id, "pro", "cancelled", "sub_123", "9999-01-01T00:00:00+00:00"))
        db.commit()
    entitlements = EntitlementService(store).get(user_id)
    assert entitlements["plan"] == "free"
    assert entitlements["features"]["cloud"] is False


def test_subscription_metadata_can_map_before_checkout_event(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    user_id = verified_user(store, "ordering@example.com")
    service = BillingWebhookService(store, "whsec_test")
    service._sync_subscription({"id": "sub_ordered_first", "customer": "cus_later", "status": "active", "metadata": {"user_id": user_id, "plan_id": "pro"}, "items": {"data": []}})
    with store.connect() as db:
        row = db.execute("SELECT user_id,plan_id,status FROM subscriptions WHERE provider_ref=?", ("sub_ordered_first",)).fetchone()
    assert row["user_id"] == user_id
    assert row["plan_id"] == "pro"
    assert row["status"] == "active"


def test_unknown_stripe_price_never_falls_back_to_pro(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = make_store(tmp_path)
    service = BillingWebhookService(store, "whsec_test")
    monkeypatch.setenv("STRIPE_PRICE_PRO", "price_pro")
    monkeypatch.setenv("STRIPE_PRICE_TEAM", "price_team")
    monkeypatch.setenv("STRIPE_PRICE_ENTERPRISE", "price_enterprise")
    with pytest.raises(ValueError, match="unknown ROX plan"):
        service._plan_from_subscription({"metadata": {}, "items": {"data": [{"price": {"id": "price_attacker_or_unknown"}}]}})


def test_unassociated_subscription_is_retryable(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    service = BillingWebhookService(store, "whsec_test")
    with pytest.raises(ValueError, match="not associated"):
        service._sync_subscription({"id": "sub_unmapped", "customer": "cus_unknown", "status": "active", "metadata": {"plan_id": "pro"}, "items": {"data": []}})


def test_proration_invoice_does_not_grant_monthly_credits(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    user_id = verified_user(store, "invoice@example.com")
    with store.connect() as db:
        db.execute("UPDATE users SET stripe_customer_id=? WHERE id=?", ("cus_invoice", user_id))
        db.execute("UPDATE subscriptions SET plan_id=?,status=?,provider_ref=? WHERE user_id=?", ("pro", "active", "sub_invoice", user_id))
        db.commit()
    service = BillingWebhookService(store, "whsec_test")
    service.handle_invoice_payment_succeeded({"data": {"object": {"subscription": "sub_invoice", "billing_reason": "subscription_update"}}})
    assert UsageLedger(store).balance(user_id) == 1000


def test_webhook_event_claim_is_idempotent(tmp_path: Path) -> None:
    store = make_store(tmp_path)
    service = BillingWebhookService(store, "whsec_test")
    event = {"id": "evt_same", "type": "customer.subscription.updated"}
    assert service._claim_event(event) is True
    assert service._claim_event(event) is False

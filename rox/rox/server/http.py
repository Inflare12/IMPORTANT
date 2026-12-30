from __future__ import annotations

import json
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse
from uuid import uuid4

from rox.server.account import AccountService
from rox.server.billing import BillingWebhookService
from rox.server.entitlements import EntitlementService
from rox.server.logging import RequestLogger, setup_logging
from rox.server.migrations import run_migrations
from rox.server.rate_limit import RATE_LIMITS, get_rate_limiter
from rox.server.store import AccountStore
from rox.server.stripe_service import StripeService
from rox.server.usage import UsageLedger


class ROXAPI:
    def __init__(self, db_path, billing_secret: str | None = None):
        run_migrations(db_path)
        self.store = AccountStore(db_path)
        self.accounts = AccountService(self.store)
        self.usage = UsageLedger(self.store)
        self.entitlements = EntitlementService(self.store)
        try:
            self.billing = BillingWebhookService(self.store, billing_secret)
        except RuntimeError:
            self.billing = None
        try:
            self.stripe = StripeService(self.store)
        except RuntimeError:
            self.stripe = None
        self.rate_limiter = get_rate_limiter()
        self.allowed_origin = os.getenv("ROX_ALLOWED_ORIGIN", "")
        self.logger = setup_logging(
            level=os.getenv("ROX_LOG_LEVEL", "INFO"),
            log_file=os.getenv("ROX_LOG_FILE"),
            json_format=os.getenv("ROX_LOG_JSON", "true").lower() == "true",
        )
        self.request_logger = RequestLogger(self.logger)

    def handler(self):
        api = self

        class Handler(BaseHTTPRequestHandler):
            def _request_id(self) -> str:
                value = self.headers.get("X-Request-ID", "").strip()
                return value[:128] if value else uuid4().hex

            def _send(self, status: int, payload=None, extra_headers=None):
                request_id = getattr(self, "_request_id_value", self._request_id())
                raw = b"" if status == 204 else json.dumps(payload if payload is not None else {}, sort_keys=True).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Cache-Control", "no-store")
                self.send_header("X-Request-ID", request_id)
                if api.allowed_origin:
                    self.send_header("Access-Control-Allow-Origin", api.allowed_origin)
                    self.send_header("Vary", "Origin")
                if extra_headers:
                    for key, value in extra_headers.items():
                        self.send_header(key, str(value))
                self.end_headers()
                if raw:
                    self.wfile.write(raw)

            def do_OPTIONS(self):
                self._request_id_value = self._request_id()
                self.send_response(204)
                self.send_header("X-Request-ID", self._request_id_value)
                if api.allowed_origin:
                    self.send_header("Access-Control-Allow-Origin", api.allowed_origin)
                    self.send_header("Vary", "Origin")
                self.send_header("Access-Control-Allow-Headers", "Content-Type,Authorization,X-ROX-Signature,X-Request-ID,Stripe-Signature")
                self.send_header("Access-Control-Allow-Methods", "GET,POST,OPTIONS")
                self.send_header("Access-Control-Max-Age", "600")
                self.end_headers()

            def _body(self) -> bytes:
                try:
                    length = int(self.headers.get("Content-Length", "0"))
                except ValueError as exc:
                    raise ValueError("invalid content length") from exc
                if length > 2 * 1024 * 1024:
                    raise ValueError("request body too large")
                return self.rfile.read(length) if length else b"{}"

            def _user(self):
                value = self.headers.get("Authorization", "")
                token = value.removeprefix("Bearer ").strip()
                return api.accounts.user_for_token(token) if token else None

            def _check_rate_limit(self, limit_type="default") -> bool:
                client_ip = self.client_address[0]
                config = RATE_LIMITS.get(limit_type, RATE_LIMITS["default"])
                if not api.rate_limiter.check(client_ip, config["limit"], config["window"]):
                    self._send(429, {"error": "rate_limit_exceeded"}, {"Retry-After": config["window"], "X-RateLimit-Limit": config["limit"], "X-RateLimit-Remaining": 0})
                    return False
                self._rate_headers = {"X-RateLimit-Limit": config["limit"], "X-RateLimit-Remaining": api.rate_limiter.get_remaining(client_ip, config["limit"], config["window"])}
                return True

            def _finish(self, status, payload, user=None):
                self._send(status, payload, getattr(self, "_rate_headers", None))
                api.request_logger.log_request(self.command, self.path, user, status, (time.time() - self._start_time) * 1000)

            def do_POST(self):
                self._start_time = time.time()
                self._request_id_value = self._request_id()
                path = urlparse(self.path).path
                if not self._check_rate_limit("auth" if path.startswith("/v1/auth") else "default"):
                    return
                user = self._user()
                try:
                    if path == "/v1/billing/webhook":
                        if not api.billing:
                            return self._finish(503, {"error": "billing_not_configured"})
                        api.billing.apply(self._body(), self.headers.get("Stripe-Signature", ""))
                        return self._finish(200, {"ok": True})
                    body = json.loads(self._body())
                    if path == "/v1/auth/register":
                        token = api.accounts.register(body.get("email", ""), body.get("password", ""))
                        return self._finish(201, {"token": token, "email_verification_required": os.getenv("ROX_REQUIRE_EMAIL_VERIFICATION", "true").lower() == "true"})
                    if path == "/v1/auth/login":
                        return self._finish(200, {"token": api.accounts.login(body.get("email", ""), body.get("password", ""))})
                    if path == "/v1/auth/logout":
                        api.accounts.logout(self.headers.get("Authorization", "").removeprefix("Bearer ").strip())
                        return self._finish(204, None, user)
                    if path == "/v1/auth/delete":
                        if not user:
                            return self._finish(401, {"error": "unauthorized"})
                        if api.stripe:
                            try:
                                api.stripe.cancel_subscription(user, at_period_end=False)
                            except ValueError:
                                pass
                        api.accounts.delete_account(user)
                        return self._finish(204, None, user)
                    if path == "/v1/auth/verify-email":
                        token = body.get("token")
                        if not token:
                            return self._finish(400, {"error": "token_required"})
                        return self._finish(200, {"verified": api.accounts.verify_email(token)})
                    if path == "/v1/auth/resend-verification":
                        email = body.get("email")
                        if not email:
                            return self._finish(400, {"error": "email_required"})
                        # Deliberately return the same response regardless of account state to avoid enumeration.
                        api.accounts.resend_verification(email)
                        return self._finish(200, {"sent": True})
                    if path == "/v1/auth/request-password-reset":
                        email = body.get("email")
                        if not email:
                            return self._finish(400, {"error": "email_required"})
                        token = api.accounts.request_password_reset(email)
                        payload = {"sent": True}
                        if api.accounts._debug_auth_tokens_enabled() and token:
                            payload["debug_token"] = token
                        return self._finish(200, payload)
                    if path == "/v1/auth/reset-password":
                        token, new_password = body.get("token"), body.get("new_password")
                        if not token or not new_password:
                            return self._finish(400, {"error": "token_and_password_required"})
                        if not api.accounts.reset_password(token, new_password):
                            return self._finish(400, {"error": "invalid_or_expired_token"})
                        return self._finish(200, {"reset": True})
                    if path == "/v1/usage/authorize":
                        if not user:
                            return self._finish(401, {"error": "unauthorized"})
                        request_id = api.usage.authorize(user, int(body.get("estimated_credits", 0)))
                        return self._finish(200, {"request_id": request_id, "credits": api.usage.balance(user)}, user)
                    if path == "/v1/usage/record":
                        if not user:
                            return self._finish(401, {"error": "unauthorized"})
                        api.usage.record(user, str(body.get("request_id", "")), str(body.get("model", "unknown"))[:200], int(body.get("input_tokens", 0)), int(body.get("output_tokens", 0)), int(body.get("cached_tokens", 0)), int(body.get("tool_calls", 0)), int(body.get("credits", 0)), body.get("metadata") if isinstance(body.get("metadata"), dict) else {})
                        return self._finish(200, {"recorded": True, "credits": api.usage.balance(user)}, user)
                    if path == "/v1/billing/checkout":
                        if not user:
                            return self._finish(401, {"error": "unauthorized"})
                        if not api.stripe:
                            return self._finish(503, {"error": "billing_not_configured"}, user)
                        success_url, cancel_url = os.getenv("ROX_CHECKOUT_SUCCESS_URL", ""), os.getenv("ROX_CHECKOUT_CANCEL_URL", "")
                        if not success_url or not cancel_url:
                            return self._finish(503, {"error": "checkout_urls_not_configured"}, user)
                        return self._finish(200, api.stripe.create_checkout_session(user, body.get("plan_id", ""), success_url, cancel_url), user)
                    if path == "/v1/billing/portal":
                        if not user:
                            return self._finish(401, {"error": "unauthorized"}, user)
                        if not api.stripe:
                            return self._finish(503, {"error": "billing_not_configured"}, user)
                        return_url = os.getenv("ROX_BILLING_RETURN_URL", "")
                        if not return_url:
                            return self._finish(503, {"error": "billing_return_url_not_configured"}, user)
                        return self._finish(200, api.stripe.create_customer_portal_session(user, return_url), user)
                    if path == "/v1/billing/change-plan":
                        if not user:
                            return self._finish(401, {"error": "unauthorized"})
                        if not api.stripe:
                            return self._finish(503, {"error": "billing_not_configured"}, user)
                        plan_id = str(body.get("plan_id", "")).strip().lower()
                        if plan_id not in {"pro", "team", "enterprise"}:
                            return self._finish(400, {"error": "invalid_plan"}, user)
                        return self._finish(200, api.stripe.change_subscription_plan(user, plan_id), user)
                    if path == "/v1/billing/cancel":
                        if not user:
                            return self._finish(401, {"error": "unauthorized"})
                        if not api.stripe:
                            return self._finish(503, {"error": "billing_not_configured"}, user)
                        return self._finish(200, api.stripe.cancel_subscription(user, bool(body.get("at_period_end", True))), user)
                    return self._finish(404, {"error": "not_found"}, user)
                except json.JSONDecodeError:
                    return self._finish(400, {"error": "invalid_json"}, user)
                except PermissionError as exc:
                    return self._finish(403, {"error": str(exc)}, user)
                except ValueError as exc:
                    return self._finish(400, {"error": str(exc)}, user)
                except Exception:
                    api.logger.exception("Unhandled ROX API error")
                    return self._finish(500, {"error": "internal_error"}, user)

            def do_GET(self):
                self._start_time = time.time()
                self._request_id_value = self._request_id()
                path = urlparse(self.path).path
                if not self._check_rate_limit():
                    return
                try:
                    if path == "/v1/health":
                        with api.store.connect() as db:
                            db.execute("SELECT 1").fetchone()
                        return self._finish(200, {"status": "healthy", "database": "connected"})
                    user = self._user()
                    if path == "/v1/auth/introspect":
                        if not user:
                            return self._finish(401, {"error": "unauthorized"})
                        return self._finish(200, {"authenticated": True, "user_id": user}, user)
                    if not user:
                        return self._finish(401, {"error": "unauthorized"})
                    if path == "/v1/account":
                        return self._finish(200, {"user_id": user, "credits": api.usage.balance(user), "entitlements": api.entitlements.get(user)}, user)
                    if path == "/v1/usage":
                        with api.store.connect() as db:
                            rows = db.execute("SELECT request_id,model,input_tokens,output_tokens,tool_calls,estimated_cost,created_at FROM usage_events WHERE user_id=? ORDER BY created_at DESC LIMIT 200", (user,)).fetchall()
                        return self._finish(200, {"events": [dict(row) for row in rows]}, user)
                    if path == "/v1/entitlements":
                        return self._finish(200, api.entitlements.get(user), user)
                    if path == "/v1/subscription":
                        if not api.stripe:
                            return self._finish(503, {"error": "billing_not_configured"}, user)
                        return self._finish(200, api.stripe.get_subscription_status(user), user)
                    return self._finish(404, {"error": "not_found"}, user)
                except Exception:
                    api.logger.exception("Unhandled ROX API error")
                    return self._finish(500, {"error": "internal_error"}, user if 'user' in locals() else None)

            def log_message(self, *_args):
                return

        return Handler


def serve(api: ROXAPI, host="127.0.0.1", port=8765) -> None:
    ThreadingHTTPServer((host, port), api.handler()).serve_forever()

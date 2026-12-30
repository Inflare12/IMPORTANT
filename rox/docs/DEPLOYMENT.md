# ROX Production Deployment Guide

ROX is split into two production surfaces:

1. `website/` — static Vercel site and cloud LOXY function.
2. Python API — long-running authenticated account, billing and usage service with persistent SQLite storage.

## Recommended topology

`Browser / ROX.exe → Vercel website → account proxy → Python API → SQLite + Stripe`

`ROX.exe → Cloud LOXY → Vercel AI function → AI Gateway/OpenAI`

The cloud AI function must authenticate every request against the Python API before spending provider credits.

## Required API environment variables

### Authentication and email

- `ROX_ENV=production` — enables production-safe behavior; authentication debug tokens are never exposed.
- `ROX_ALLOWED_ORIGIN` — exact production website origin.
- `ROX_PUBLIC_URL` — public website origin used in verification/reset links.
- `ROX_REQUIRE_EMAIL_VERIFICATION=true` — require verified email before authenticated API access.
- `ROX_SMTP_HOST`
- `ROX_SMTP_PORT=587`
- `ROX_SMTP_USERNAME`
- `ROX_SMTP_PASSWORD`
- `ROX_EMAIL_FROM`

### Stripe

- `STRIPE_SECRET_KEY`
- `STRIPE_WEBHOOK_SECRET`
- `STRIPE_PRICE_PRO`
- `STRIPE_PRICE_TEAM`
- `STRIPE_PRICE_ENTERPRISE`
- `ROX_CHECKOUT_SUCCESS_URL`
- `ROX_CHECKOUT_CANCEL_URL`
- `ROX_BILLING_RETURN_URL`

### Server

- `ROX_SERVER_DB` — persistent SQLite path.
- `ROX_SERVER_HOST` — use `0.0.0.0` in containers.
- `ROX_SERVER_PORT` — falls back to the platform `PORT` variable.
- `ROX_LOG_LEVEL`
- `ROX_LOG_FILE`
- `ROX_LOG_JSON=true`
- `ROX_DEBUG_AUTH_TOKENS=false` — development-only diagnostic mode; it is ignored when `ROX_ENV=production`.

Never commit any secret value to Git.

## Render deployment

`render.yaml` and `Dockerfile` are included for a persistent-disk deployment. Create a Render Blueprint from this repository, then fill the secret/sync-false environment variables in the Render dashboard.

The service health check is:

`GET /v1/health`

Mount the persistent disk at `/data`; the blueprint stores the database at `/data/server.db`.

Before accepting paid customers, configure backups outside the application disk. The included `scripts/backup_server_db.py` creates an online-consistent SQLite copy; copy those backups to independent durable storage.

## Vercel deployment

The Vercel project should use `website/` as its root directory. Configure:

- `ROX_AUTH_API_URL` — the public Python API origin, without a trailing slash.
- `AI_GATEWAY_API_KEY` or another supported AI provider credential.
- `ROX_ALLOWED_ORIGIN` — the exact website origin for the cloud AI function.
- `ROX_SELECTED_MODEL` — optional model override.

The website account proxy reads `ROX_AUTH_API_URL` and forwards authenticated account/billing requests to the Python API without exposing the API hostname to the browser.

Stripe webhooks must point directly to the Python API. Do not send them through the Vercel account proxy because Stripe signatures require the exact raw request body.

## Stripe webhook

Configure:

`https://<api-domain>/v1/billing/webhook`

Enable:

- `checkout.session.completed`
- `customer.subscription.created`
- `customer.subscription.updated`
- `customer.subscription.deleted`
- `invoice.payment_succeeded`

Stripe signatures are verified against the exact raw body. Event IDs are idempotent. Failed processing releases the event claim so Stripe can retry.

Checkout stores the user/plan metadata on both the Checkout Session and the resulting Subscription, avoiding ordering-dependent subscription mapping.

Unknown Stripe prices are rejected rather than silently mapped to a paid plan.

## Account security

- Email verification is required by default.
- Verification links expire after 24 hours and can be resent without revealing whether an address has an account.
- Sessions are bearer tokens and are stored only as SHA-256 hashes in SQLite.
- Password reset tokens are single-use and expire after one hour.
- Resetting a password invalidates existing sessions.
- Rate limiting is applied before authentication and sensitive operations.
- API responses include request IDs.
- Browser-facing Vercel responses use security headers and a restrictive CSP.
- Account deletion cancels an active Stripe subscription immediately before deleting server-side account data.

CSRF protection is not required for bearer-only API calls because credentials are not automatically attached by the browser as cookies. The website stores its session token in `sessionStorage` rather than a persistent cookie.

## Database and backups

SQLite foreign keys and WAL mode should be enabled for the persistent deployment. The database must be backed up outside the application disk. A production backup schedule should be configured at the hosting/storage layer before accepting paid customers.

## Local development

```bash
python -m pip install -e ".[dev,server]"
python -m rox.server
```

For local auth development without SMTP, set `ROX_REQUIRE_EMAIL_VERIFICATION=false`.

## Verification checklist

1. `GET /v1/health` returns 200 without authentication.
2. Registration creates an unverified account and sends verification mail when SMTP is configured.
3. Unverified users cannot log in or call authenticated endpoints.
4. Verification can be resent without account enumeration.
5. Password reset invalidates existing sessions.
6. Checkout uses only fixed server-side redirect URLs.
7. Stripe webhook signatures reject invalid requests.
8. Replaying the same Stripe event is idempotent.
9. Webhook events that cannot yet be associated with an account are retried rather than permanently acknowledged.
10. Upgrade/downgrade/cancel changes are reflected by Stripe webhooks.
11. Cancelled subscriptions do not retain paid entitlements.
12. Usage authorization and settlement are server-side and atomic at settlement.
13. The cloud AI function authenticates before provider spend.
14. `pytest -q` and `python -m compileall -q rox` pass in CI.
15. The production API has persistent storage and an external backup schedule.

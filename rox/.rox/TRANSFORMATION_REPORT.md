# ROX Production Transformation Report

**Date:** 2026-10-13
**Release:** 2.1.1
**Status:** IMPLEMENTATION COMPLETE / PRODUCTION CONFIGURATION + EXTERNAL VERIFICATION REMAIN

## Implemented

- Account registration, login, logout, session hashing and expiry.
- Email verification and password-reset email delivery through configurable SMTP.
- Verified-email enforcement for authenticated API sessions.
- Password reset invalidates existing sessions and reset tokens are single-use/expiring.
- Account deletion cleanup and immediate cancellation of an active Stripe subscription.
- Database bootstrap plus versioned migrations.
- SQLite foreign-key enforcement, busy timeout and persistent-disk deployment configuration.
- In-memory API rate limiting, request IDs and structured request logging.
- Unauthenticated health endpoint.
- Stripe checkout, portal, cancellation, and paid-plan changes.
- Stripe metadata on both Checkout Session and resulting Subscription.
- Stripe raw-body signature verification and idempotent webhook processing.
- Subscription plan resolution from metadata or configured Stripe price IDs.
- Paid entitlements only for active/trialing/past-due subscriptions; cancelled subscriptions fall back to Free.
- Server-authoritative ROX Credit authorization and atomic settlement.
- Authenticated cloud-LOXY gateway with server-side credit accounting.
- Same-origin website account API proxy.
- Functional account dashboard for authentication, usage, billing and account deletion.
- Pricing page connected to the account flow.
- Verification and password-reset landing pages.
- Vercel security headers/CSP.
- Docker + Render persistent-server deployment blueprint.
- Online-consistent SQLite backup utility.
- Server, billing and usage regression tests.
- CI compilation/test workflow.

## Important security decisions

- Bearer tokens are stored hashed in SQLite; browser sessions use `sessionStorage`, not persistent cookies.
- Checkout and portal redirect destinations are server configured.
- Cloud AI requests require authenticated account access before provider spend.
- The cloud AI function never accepts arbitrary provider credentials from the client.
- Browser-facing content uses restrictive security headers and user-controlled usage data is escaped before rendering.
- CSRF is not required for the current bearer-only browser API. If cookie authentication is introduced later, CSRF protection becomes mandatory.

## External production configuration still required

The repository is now substantially complete, but no source-code change can create third-party production credentials or a real customer environment. Before charging customers, configure:

1. A transactional SMTP provider.
2. Stripe products/prices and the production webhook endpoint.
3. A persistent API deployment using `render.yaml` or an equivalent host.
4. Vercel `ROX_AUTH_API_URL` and AI provider credentials.
5. Vercel/website production domain and exact `ROX_ALLOWED_ORIGIN`.
6. Automated off-host database backups and a restore test.
7. A staging end-to-end payment test using Stripe test mode.

## Launch acceptance test

A commercial launch is complete only when the real staging environment passes:

`register → email verification → login → account → cloud AI → usage charge → checkout → checkout webhook → paid entitlement → plan change → cancellation → free entitlement → password reset → account deletion`

The implementation should not be described as fully live until this external configuration and end-to-end test have passed.

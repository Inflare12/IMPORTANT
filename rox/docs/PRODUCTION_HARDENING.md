# ROX Production Hardening

This document records the production-critical invariants for the ROX server.

## Authentication

- Registration must insert every column defined by the users schema.
- Password reset tokens are single-use and expire after one hour.
- Session tokens are stored hashed and expire after 30 days.
- Authentication errors must not disclose whether an account exists.

## Billing

- Stripe webhook signatures must be verified against the exact raw HTTP request body.
- Webhook delivery must be idempotent before mutating subscription or credit state.
- The client must never be able to select arbitrary Stripe success/cancel destinations in production.
- Subscription state is synchronized from Stripe webhook events.

## HTTP

- CORS must not use a wildcard when credentials or authorization are used.
- Every request receives a request ID for tracing.
- Rate-limit headers are emitted before the response body.
- JSON parsing errors return a controlled 400 response.

## Database

- Migrations are safe on both a fresh database and an existing pre-migration database.
- SQLite foreign keys are enabled on every connection.
- Schema initialization and migrations are separate concerns: initialization creates the baseline schema; migrations evolve older installations.

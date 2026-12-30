# Cloud AI Architecture

ROX is a Windows desktop application. The public website is only the download, documentation, privacy, and terms front door.

Production AI flow:

ROX.exe → ROX Cloud API → Loxy → OpenAI → Loxy → ROX.exe

No AI model is loaded in the desktop executable.

## Environment variables

Server-side only:
- OPENAI_API_KEY (or ROX_OPENAI_API_KEY)
- ROX_LOXY_MODEL (default gpt-6-luna)
- ROX_PROJECT_MODEL (default gpt-6-luna)
- ROX_REASONING_MODEL (default gpt-6-sol)

Desktop:
- ROX_API_URL only. This is a URL, not a secret.

Do not ship OpenAI, Supabase secret, Stripe, Resend, or Vercel credentials in ROX.exe.

## Prototype limitation

The cloud AI endpoint is intentionally small for the prototype. It has no user-account authentication or per-user quota enforcement yet. Before public distribution, add authenticated sessions, server-authoritative usage/credits, rate limiting, and project authorization. These belong in the cloud backend, not in the executable.

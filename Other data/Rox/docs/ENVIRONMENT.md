# ROX environment configuration

## Vercel — server-side secrets

Set these in the **ROX website Vercel project → Settings → Environment Variables**.

Required for cloud AI:
- `OPENAI_API_KEY` — your OpenAI API key. Server only.
- `ROX_LOXY_MODEL` — optional; defaults to `gpt-6-luna`.
- `ROX_PROJECT_MODEL` — optional; defaults to `gpt-6-luna`.
- `ROX_REASONING_MODEL` — optional; defaults to `gpt-6-sol`.

Do not prefix secrets with `NEXT_PUBLIC_`.

## ROX.exe — client configuration

The executable needs only:

- `ROX_API_URL` — the HTTPS URL of the ROX cloud API.

This is not a secret and may be compiled into the release configuration.

## Not needed yet

The current cloud AI prototype does not require:
- Supabase keys
- Stripe keys
- Resend keys
- Vercel API tokens

Those are added only when the corresponding cloud features are wired into ROX.

## Security rule

Never put `OPENAI_API_KEY`, Supabase secret keys, Stripe secret keys, Resend API keys, or Vercel credentials in ROX.exe or the Git repository.

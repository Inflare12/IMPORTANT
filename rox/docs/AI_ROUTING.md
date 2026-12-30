# ROX AI Routing

ROX uses a two-stage model architecture.

## 1. LOXY always runs first

Every natural-language request that reaches the AI layer is sent to the configured ROX Cloud LOXY service first. LOXY performs project-aware context triage and decides whether the request is simple or needs deeper agent planning.

ROX does not allow the desktop UI to replace LOXY with another first-stage model.

## 2. Heavy model escalation

When LOXY marks a request as intensive, ROX can use the user's selected secondary model to produce the deeper structured plan. The selected model is configurable independently of LOXY.

Supported profiles include:

- Gemini Flash through Vercel AI Gateway
- Claude Sonnet through Vercel AI Gateway
- Claude Opus through Vercel AI Gateway
- GPT Luna through Vercel AI Gateway
- Gemini Flash direct
- Claude Sonnet direct
- Claude Opus direct
- GPT Luna direct

The gateway profiles require one Vercel AI Gateway key. Direct profiles require the corresponding provider key.

## 3. Credential isolation

Provider keys are stored using the operating-system credential vault through Python `keyring` when available. Environment variables remain supported for automation and development. Keys are never written to the selected robotics project, Git repository, agent plan, or LOXY request.

The ROX Cloud key is separate from secondary provider keys. The secondary provider key is sent only to the selected provider endpoint.

## 4. Tool safety

The heavy model receives the same bounded tool schemas and project context that ROX exposes to its agent runtime. It must return a structured plan using only registered tools. ROX still validates permissions and requires approval for modifying, executing, or high-risk plans.

The model does not receive arbitrary shell access merely because it is selected as the heavy model.

## 5. Model hosting

The Vercel `roxx-ai` deployment is the authenticated LOXY gateway. The gateway must only report `inference_configured=true` after a real LOXY inference upstream is configured. It must not silently substitute Gemini, Claude, OpenAI, or another model and call that model LOXY.

The actual LOXY model runtime can be attached later through `LOXY_UPSTREAM_URL`.

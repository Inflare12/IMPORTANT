# Loxy

Loxy is ROX's project-aware intelligence layer.

USER -> LOXY -> AI ROUTER -> ROX AGENT -> TOOLS -> PROJECT/SIMULATOR

Loxy builds a compact ProjectContextSnapshot instead of sending an entire repository
to a model. It classifies requests as simple or consequential and routes simple
project questions to a fast model while escalating engineering work to a stronger model.

## API configuration

Set ROX_OPENAI_API_KEY (preferred) or OPENAI_API_KEY before launching ROX.

Optional model overrides:
- ROX_LOXY_MODEL: gpt-6-luna
- ROX_PROJECT_MODEL: gpt-6-luna
- ROX_REASONING_MODEL: gpt-6-sol

The key is read at runtime and is never stored in the repository.

## Data boundary

Loxy excludes .env files, .git, virtual environments, caches, and dependency
directories from its compact context. The OpenAI provider uses the Responses API
with store=false.

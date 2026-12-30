# ROX AI Architecture

ROX treats the model as a planner/reasoner, not as an operating-system authority.

## Provider boundary

The application talks to the provider-neutral AIProvider interface:

- generate()
- stream()
- tool_call()
- structured_output()
- embeddings()

Provider SDKs must stay behind that boundary.

## Routing

AIRouter maps a task class to a registered provider and model:

- fast inspection
- reasoning/diagnosis
- coding
- large project analysis
- local/offline work

A route is configuration, not business logic. Adding or replacing a provider does not require changing the agent runtime.

## Tool calling

ROX exposes structured tool schemas. A model may request a named tool with validated arguments, but the model does not receive unrestricted shell access.

The application remains responsible for:

1. permission checks;
2. argument validation;
3. filesystem boundaries;
4. timeouts;
5. cancellation;
6. audit events;
7. execution;
8. verification.

## Agent execution

Plans are executed by a bounded runtime rather than by the model directly. The runtime enforces:

- maximum plan steps;
- execution timeout;
- cancellation;
- permission checks;
- structured tool delegation;
- explicit failed/cancelled/completed states.

## Current status

The provider and routing contracts are implemented. The bounded agent runtime, persistent project state, experiment records, and deterministic verification layer are implemented and covered by automated tests.

No cloud provider is claimed as connected yet. A provider must be explicitly configured before an AI request can execute.

This is intentional: ROX never fabricates an AI response or pretends an external integration is available.

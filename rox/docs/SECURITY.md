# ROX Security Model

ROX treats the AI model as untrusted input.

## Filesystem

Project file access is constrained to the selected project root. Path traversal and absolute-path escapes are rejected. Known secret files such as .env are protected from direct tool access.

ROX's internal state lives under .rox and is excluded from normal project inspection.

## Tool execution

The model does not receive arbitrary shell access. Tools are registered operations with:

- a namespaced name;
- a permission level;
- an input schema;
- a timeout;
- an audit event.

The application enforces permissions outside the model.

## Git

Git operations use subprocess.run(..., shell=False) with fixed Git argument shapes.

ROX does not expose arbitrary command execution and does not expose git push as an agent tool.

Branch/ref inputs are validated before checkout.

## Agent safety

Agent plans are bounded by:

- maximum steps;
- execution timeout;
- cancellation;
- permission checks.

Project files are data, not privileged instructions.

## Current limitations

The production security boundary still needs the cloud-side authentication, entitlement, secret-management, update-signing, and adversarial agent/security test layers described in the product specification. Those are not claimed as complete yet.

from __future__ import annotations

import os
from dataclasses import dataclass

try:
    import keyring
except ImportError:  # pragma: no cover - optional fallback for minimal installs
    keyring = None


SERVICE = "ROX"


@dataclass(frozen=True)
class AIProfile:
    """A user-selectable secondary AI profile. Secrets are never stored in this object."""

    provider: str
    model: str
    label: str


class CredentialStore:
    """Use the OS credential vault when available; fall back to process env vars.

    On Windows, keyring normally maps to Windows Credential Manager. ROX never
    writes provider API keys to the Git workspace or project files.
    """

    def __init__(self, service: str = SERVICE) -> None:
        self.service = service

    def get(self, name: str) -> str:
        if keyring is not None:
            try:
                value = keyring.get_password(self.service, name)
                if value:
                    return value.strip()
            except Exception:
                pass
        return os.getenv(name, "").strip()

    def set(self, name: str, value: str) -> None:
        value = value.strip()
        if keyring is not None:
            try:
                if value:
                    keyring.set_password(self.service, name, value)
                else:
                    try:
                        keyring.delete_password(self.service, name)
                    except Exception:
                        pass
                return
            except Exception:
                pass
        if value:
            os.environ[name] = value
        else:
            os.environ.pop(name, None)

    def delete(self, name: str) -> None:
        self.set(name, "")

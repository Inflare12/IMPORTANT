from __future__ import annotations

import hashlib
import hmac
import os
import secrets
from pathlib import Path

PROTECTED_NAMES = {".env", ".env.local", ".env.production", ".git-credentials"}
PROTECTED_DIRECTORIES = {".git", ".rox"}
SCRYPT_MAXMEM = 128 * 1024 * 1024

def _scrypt(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=1, maxmem=SCRYPT_MAXMEM)

def ensure_relative(root: Path, relative_path: str) -> Path:
    candidate = (root / relative_path).resolve()
    root = root.resolve()
    try:
        candidate.relative_to(root)
    except ValueError as exc:
        raise PermissionError("Path escapes the selected project root.") from exc
    if any(part in PROTECTED_DIRECTORIES for part in candidate.relative_to(root).parts):
        raise PermissionError("Protected project metadata directories are not accessible to ROX.")
    if candidate.name in PROTECTED_NAMES:
        raise PermissionError("Protected credential files are not accessible to ROX.")
    return candidate

def hash_password(password: str, salt: bytes | None = None) -> tuple[str, str]:
    if len(password) < 12:
        raise ValueError("Password must contain at least 12 characters.")
    salt = salt or os.urandom(16)
    digest = _scrypt(password, salt)
    return salt.hex(), digest.hex()

def verify_password(password: str, salt_hex: str, digest_hex: str) -> bool:
    try:
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
        actual = _scrypt(password, salt)
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False

def new_token() -> str:
    return secrets.token_urlsafe(32)

def sign_payload(payload: bytes, secret: bytes) -> str:
    return hmac.new(secret, payload, hashlib.sha256).hexdigest()

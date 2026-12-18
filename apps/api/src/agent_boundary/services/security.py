"""Token, password and CSRF primitives."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

_hasher = PasswordHasher()  # argon2id with library defaults
_DUMMY_HASH = _hasher.hash("agent-boundary-dummy-password")

TASK_TOKEN_PREFIX = "abt_"  # noqa: S105 - prefix, not a secret
SESSION_PREFIX = "abs_"


def new_token(prefix: str) -> str:
    return prefix + base64.urlsafe_b64encode(secrets.token_bytes(32)).decode().rstrip("=")


def token_digest(token: str) -> bytes:
    return hashlib.sha256(token.encode("utf-8")).digest()


async def hash_password(password: str) -> str:
    return await asyncio.to_thread(_hasher.hash, password)


async def verify_password(stored: str | None, password: str) -> bool:
    """Constant-work verification: a dummy hash is checked when the user is unknown."""
    target = stored or _DUMMY_HASH
    try:
        ok = await asyncio.to_thread(_hasher.verify, target, password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False
    return bool(ok) and stored is not None


def csrf_token(secret: bytes, session_digest: bytes) -> str:
    return hmac.new(secret, session_digest, hashlib.sha256).hexdigest()


def csrf_valid(secret: bytes, session_digest: bytes, presented: str | None) -> bool:
    return bool(presented) and hmac.compare_digest(
        csrf_token(secret, session_digest), presented or ""
    )

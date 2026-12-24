"""Token, password and CSRF primitives."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import os
import secrets
from pathlib import Path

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


CSRF_CONTEXT = b"agent-boundary/csrf/v1"
MIN_SECRET_BYTES = 32


class SecretFileError(Exception):
    """The shared secret file is missing, unreadable, too short or too widely readable."""


def load_shared_secret(path: Path) -> bytes:
    """Derive the CSRF key from a secret file shared by every API worker.

    The file holds at least 32 bytes of random material (``ab-admin gen-secret`` writes 64 hex
    characters). The key is derived with a fixed context, so the file is never used directly.
    Replacing the file invalidates every CSRF token (operators reload the page); sessions, which
    are stored in the database, are not affected.
    """
    try:
        st = path.stat()
        raw = path.read_bytes().strip()
    except OSError as exc:
        raise SecretFileError(f"cannot read session secret file {path}: {exc.strerror}") from None
    if st.st_mode & 0o077:
        raise SecretFileError(f"session secret file {path} is readable by group or others")
    if len(raw) < MIN_SECRET_BYTES:
        raise SecretFileError(
            f"session secret file {path} holds fewer than {MIN_SECRET_BYTES} bytes")
    return hmac.new(raw, CSRF_CONTEXT, hashlib.sha256).digest()


def write_secret_file(path: Path) -> None:
    """Create a new secret file (0600). Refuses to overwrite an existing one."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(secrets.token_hex(32) + "\n")

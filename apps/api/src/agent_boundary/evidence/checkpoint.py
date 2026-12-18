"""Ed25519 signed checkpoints and signing key handling (ADR 0004)."""

from __future__ import annotations

import base64
import hashlib
import os
import stat
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

from agent_boundary.evidence.canonical import canonical_bytes


class SigningKeyError(Exception):
    """Signing key problem (missing, unreadable, or too permissive)."""


def public_raw(key: Ed25519PrivateKey | Ed25519PublicKey) -> bytes:
    pub = key.public_key() if isinstance(key, Ed25519PrivateKey) else key
    return pub.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)


def key_id_for(pub: Ed25519PublicKey) -> str:
    return hashlib.sha256(public_raw(pub)).hexdigest()[:16]


def generate_key_file(path: Path) -> Ed25519PrivateKey:
    """Create a new key file with mode 0400. Refuses to overwrite."""
    key = Ed25519PrivateKey.generate()
    seed = key.private_bytes(
        serialization.Encoding.Raw,
        serialization.PrivateFormat.Raw,
        serialization.NoEncryption(),
    )
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o400)
    with os.fdopen(fd, "wb") as f:
        f.write(base64.b64encode(seed))
    return key


def load_private_key(path: Path) -> Ed25519PrivateKey:
    try:
        st = path.stat()
    except OSError as exc:
        raise SigningKeyError(f"cannot read signing key: {exc.strerror}") from exc
    if st.st_mode & (stat.S_IRWXG | stat.S_IRWXO):
        raise SigningKeyError("signing key file must not be accessible by group or others")
    try:
        seed = base64.b64decode(path.read_bytes().strip(), validate=True)
        return Ed25519PrivateKey.from_private_bytes(seed)
    except ValueError as exc:
        raise SigningKeyError("signing key file is malformed") from exc


def checkpoint_body(
    ledger_id: str, seq_through: int, head_hash: bytes, key_id: str, created_at: str
) -> dict[str, Any]:
    return {
        "v": 1,
        "ledger_id": ledger_id,
        "seq_through": seq_through,
        "head_hash": head_hash.hex(),
        "key_id": key_id,
        "created_at": created_at,
    }


def _digest(body: dict[str, Any]) -> bytes:
    return hashlib.sha256(canonical_bytes(body)).digest()


def sign_checkpoint(key: Ed25519PrivateKey, body: dict[str, Any]) -> str:
    return key.sign(_digest(body)).hex()


def verify_checkpoint(pub: Ed25519PublicKey, body: dict[str, Any], signature_hex: str) -> bool:
    try:
        pub.verify(bytes.fromhex(signature_hex), _digest(body))
    except (InvalidSignature, ValueError):
        return False
    return True

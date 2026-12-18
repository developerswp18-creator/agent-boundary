"""Hash chain over canonical event envelopes (ADR 0004)."""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from typing import Any

from agent_boundary.evidence.canonical import canonical_bytes

GENESIS_PREFIX = b"agent-boundary/ledger/v1/"
HASH_LEN = 32


def genesis_hash(ledger_id: str) -> bytes:
    return hashlib.sha256(GENESIS_PREFIX + ledger_id.encode("utf-8")).digest()


def event_hash(prev_hash: bytes, envelope: Mapping[str, Any]) -> bytes:
    """SHA-256(prev_hash || JCS(envelope)). The envelope carries no hash fields."""
    if len(prev_hash) != HASH_LEN:
        raise ValueError("prev_hash must be 32 bytes")
    if "event_hash" in envelope or "prev_hash" in envelope:
        raise ValueError("envelope must not contain hash fields")
    return hashlib.sha256(prev_hash + canonical_bytes(dict(envelope))).digest()

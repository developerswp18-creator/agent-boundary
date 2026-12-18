"""Approval binding hash (human-authorization design section 1)."""

from __future__ import annotations

import hashlib

from agent_boundary.evidence.canonical import canonical_bytes


def args_hash(normalized_args: dict) -> str:
    return hashlib.sha256(canonical_bytes(normalized_args)).hexdigest()


def binding_hash(
    *, task_id: str, tool: str, args_hash_hex: str, grant_hash: str, policy_version_id: str
) -> str:
    body = {
        "task_id": task_id,
        "tool": tool,
        "args_hash": args_hash_hex,
        "grant_hash": grant_hash,
        "policy_version_id": policy_version_id,
    }
    return hashlib.sha256(canonical_bytes(body)).hexdigest()

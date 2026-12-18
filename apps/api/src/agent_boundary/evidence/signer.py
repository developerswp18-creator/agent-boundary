"""Holds the checkpoint signing key and registers its public half."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from agent_boundary.evidence.checkpoint import key_id_for, load_private_key, public_raw


@dataclass(frozen=True)
class Signer:
    key: Ed25519PrivateKey
    key_id: str
    public_hex: str

    @classmethod
    def from_file(cls, path: Path) -> Signer:
        key = load_private_key(path)
        return cls(key, key_id_for(key.public_key()), public_raw(key).hex())

    @classmethod
    def from_key(cls, key: Ed25519PrivateKey) -> Signer:
        return cls(key, key_id_for(key.public_key()), public_raw(key).hex())

    async def register(self, conn: AsyncConnection) -> None:
        await conn.execute(
            text(
                "INSERT INTO signing_keys (key_id, public_key) VALUES (:k, :p)"
                " ON CONFLICT (key_id) DO NOTHING"
            ),
            {"k": self.key_id, "p": self.public_hex},
        )

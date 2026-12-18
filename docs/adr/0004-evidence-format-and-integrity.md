# 0004. Evidence format and integrity model

- Status: accepted
- Date: 2026-12-18
- Related specs: `evidence-vault`, `core-slice`

## Context

Operators and auditors need evidence of what the system decided and did, and a third party must be able to check it without trusting the live service. Verification libraries and primitives were exercised in CI: `jcs 0.3.0` for RFC 8785 canonical JSON, SHA-256 from the standard library, and Ed25519 from `cryptography 51.0.1`. The CI probe confirmed canonical output is independent of key order and that an altered payload fails Ed25519 verification.

## Options considered

| Option | Detects edit | Detects delete/reorder | Cost | Notes |
|--------|--------------|------------------------|------|-------|
| Per-event signature only | Yes | Not by itself | One signature per event | Missing events are invisible |
| Hash chain only | Yes (if the head is trusted) | Yes (if the head is trusted) | One hash per event | Anyone who can rewrite the table recomputes the whole chain |
| Hash chain plus signed checkpoints | Yes | Yes, up to the last checkpoint | Hash per event, signature per checkpoint | Signature binds the head to a key |
| Merkle tree with signed roots | Yes, with inclusion proofs | Yes | More code | Useful for selective disclosure, deferred |

## Decision

Hash chain plus signed checkpoints.

- Each event is serialized with RFC 8785 JCS. `event_hash = SHA-256(prev_hash || JCS(envelope))`, where the envelope excludes the hash fields.
- A checkpoint records `{ledger_id, seq_through, head_hash, key_id, created_at}` and carries an Ed25519 signature over its JCS bytes.
- Checkpoints are created every 100 events or 5 seconds of activity, and always on export.
- Exports are bundles: `events.jsonl`, `checkpoints.jsonl`, `keys.json` (public keys), `manifest.json`. A standalone verifier with no database access checks the chain, signatures and manifest.
- The verifier reports events after the last checkpoint as "chained but unsigned".

## Stated limits (must appear in docs and UI)

- This is tamper-evident, not immutable. Someone with database write access and the signing key can produce a fully consistent forged history.
- Someone with only database write access can rewrite events and recompute the chain, but cannot produce valid checkpoint signatures for the forged head. Detection requires that a verifier holds an earlier trusted checkpoint or public key.
- Truncating the tail after the last checkpoint is undetectable without an external copy of a later checkpoint.
- Signing keys live in a file or environment in the slice. HSM or KMS custody and external anchoring of checkpoints are P1 options.

## Consequences

Append requires serializing writers per ledger (advisory lock in the same transaction as the state change). This caps throughput. The cap is measured, not assumed, in the slice's performance tasks.

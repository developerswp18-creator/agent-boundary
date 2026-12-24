# 0006. External checkpoint anchoring

- Status: proposed
- Date: 2026-12-24
- Related specs: `.kiro/specs/evidence-vault/` (EV-R09, T-EV-23; interacts with T-EV-20 key rotation)
- Relation to ADR 0004: extends it. The checkpoint body, its signature, `canonical.py` and `chain.py` stay unchanged.

## Context

### What the evidence proves today

- **Hash chain.** Each event hash is `SHA-256(prev_hash || JCS(envelope))`. The first `prev_hash` is a genesis hash bound to the `ledger_id` ([`chain.py`](../../apps/api/src/agent_boundary/evidence/chain.py)).
- **Signed checkpoints.** A checkpoint body `{v, ledger_id, seq_through, head_hash, key_id, created_at}` is signed with Ed25519 ([`checkpoint.py`](../../apps/api/src/agent_boundary/evidence/checkpoint.py), `checkpoint_body` at line 63, signing at lines 76 to 86). By default, checkpoints are created every 100 events or after 5 seconds idle following activity ([`config.py`](../../apps/api/src/agent_boundary/config.py) lines 33 to 34), and always at the start of an export ([`service.py`](../../apps/api/src/agent_boundary/evidence/service.py) line 143).
- **Bundle.** An export is a ZIP with `events.jsonl`, `checkpoints.jsonl`, `keys.json` and `manifest.json` (`export_bundle` in `service.py`).
- **Offline verification.** `ab-verify` ([`verify.py`](../../packages/verifier/src/ab_verifier/verify.py), [`cli.py`](../../packages/verifier/src/ab_verifier/cli.py)) and the independent TypeScript verifier ([`verifyBundle.ts`](../../apps/web/src/features/evidence/verify/verifyBundle.ts)) recompute the chain, check checkpoint signatures and count `chained_unsigned` events after the last checkpoint. The report field `key_trust` is `bundle_supplied` unless the auditor supplies a key via `--trusted-key` or the browser key field, then `independent` (`test_zip_bundle_and_trusted_key`). The auditor must obtain that key independently of the service. A checkpoint signed by another key then fails (`test_wrong_signing_key_detected_with_trusted_key`).
- **Database protections.** Triggers and role privileges reject UPDATE and DELETE on evidence tables (`test_evidence_tables_reject_mutation_even_for_owner`, `test_app_role_lacks_privileges`). The evidence-vault design (section 8) states that these are not an immutability guarantee.
- **Signing outage.** If signing is overdue, readiness fails and new calls are denied (`test_overdue_signing_fails_readiness_and_denies_calls_until_it_recovers`).

### What it cannot prove

The attack matrix in [`design.md`](../../.kiro/specs/evidence-vault/design.md) section 7, ADR 0004 and [`implemented-controls.md`](../security/implemented-controls.md) list three undetected attacks. This ADR addresses the first two.

1. **Tail truncation.** Someone who can get past the database protections (for example a PostgreSQL superuser) deletes the newest events and checkpoints. The next export ends at an older checkpoint and verifies. `test_truncation_after_last_checkpoint_is_documented_limit` asserts this: a bundle cut at its last checkpoint is `ok` with `chained_unsigned` equal to 0. A cut that leaves a later checkpoint in place is detected (`test_truncation_before_last_checkpoint_detected`).
2. **Rewrite with the signing key.** The key is a file named by `AB_SIGNING_KEY_FILE`, mode 0400, checked by `load_private_key` (`test_signing_key_file_must_not_be_group_or_world_accessible`). Whoever can read that file and write the database can build a different history, re-sign every checkpoint and export a bundle that verifies, even with `--trusted-key`, because the key is the same.
3. **Withholding events from an export.** Not addressed here.

A fourth gap needs no key and no database access. Events after the last signed checkpoint in a bundle are hash-chained but unsigned (`chained_unsigned`), so anyone holding a bundle can change or add those events and recompute the chain without the signing key, and the bundle still verifies. Anchoring does not close this gap (see `events_after_anchor` in the decision).

The cause is the same for 1 and 2. Every input the verifier uses comes from the bundle, and the system under audit produces the bundle. Only the public key can come from elsewhere (`--trusted-key`, [`parallel-development.md`](../engineering/parallel-development.md) section 7). Nothing outside the deployment records which head existed when.

In this ADR, **anchoring** means placing a copy of a signed checkpoint, or a receipt for it, where the deployment's operators cannot change or withdraw it. The verifier then compares the bundle against that copy.

Key custody is unchanged: there is no HSM or KMS, and anyone who can read the key file can sign. Anchoring does not prevent key misuse. A pin is copied from an export of the audited system, so it records whatever that export contained: a history rewritten before the pin was published is pinned as rewritten. A pin constrains only bundles checked after it is published, and only as far as the publication channel is independent of the system's operators. Within those limits, a rewrite at or before the pinned checkpoint becomes detectable, and undetected misuse is limited to history after it.

### Signed-message clarification

The checkpoint signature is Ed25519 (PureEdDSA, RFC 8032) over the 32-byte digest `SHA-256(JCS(body))`, where `body` is the checkpoint without its signature. Sources:

- `checkpoint.py` lines 76 to 86: `_digest`, `sign_checkpoint`, `verify_checkpoint`.
- `verify.py` computes the digest at line 329 and verifies the signature at line 330. `verifyBundle.ts` computes the same digest at line 296 and verifies the signature at line 302.
- `.kiro/specs/evidence-vault/design.md` line 29 states it correctly.

ADR 0004 line 25 says "an Ed25519 signature over its JCS bytes". `parallel-development.md` line 85 says "over the canonical bytes of the checkpoint body". Both are imprecise. An implementer who signs or verifies the JCS bytes directly gets a mismatch on every checkpoint. The scheme is also not Ed25519ph, the RFC 8032 prehash variant, which uses different domain separation. ADR 0004 is accepted and stays unchanged; this section is the precise statement. The same 32-byte digest is the value to anchor, because both verifiers already compute it.

## Options considered

| Option | Tail truncation | Rewrite with the key | Trust assumption | Offline check | Cost and dependencies | Simplicity, consistency, reversibility |
|--------|-----------------|----------------------|------------------|---------------|-----------------------|----------------------------------------|
| A. Public transparency log (Sigstore Rekor) | Only by someone who monitors the log for our entries | Detected for history logged before the rewrite | Log operator and its witnesses | Inclusion proof: yes. Missing entry: no | Free public service, new client, outbound network, public metadata | Low simplicity; Ed25519 fit unverified; medium reversibility |
| B. RFC 3161 timestamping authority | No: tokens travel in the bundle and can be dropped with it | Partly: a rewrite cannot get tokens dated before it happened | TSA key and clock, TSA certificate obtained out of band | Yes, with the TSA certificate | Free TSAs exist; CMS/ASN.1 parsing dependency not in the stack | Medium; no chain change; high reversibility |
| C. Independent witness co-signing (C2SP tlog-witness) | Yes, for auditors who fetch the witness's latest checkpoint | Yes, at anchoring time; forks need a witness quorum to detect | Witness operators, at least one honest | Yes: cosignatures | Needs a Merkle tree and a second checkpoint format; public witnesses must be configured for our log | Low simplicity, new TCB code; low reversibility once published |
| D. Out-of-band publication plus verifier pinning | Yes, below the latest pinned checkpoint, for bundles checked after the pin is published | Yes, for history at or before the pin, for bundles checked after the pin is published; not for a rewrite made before the pin was copied | Independence of the channel and of the publisher (organizational) | Yes: a file | None: no service, no dependency, verifier-only change | High; matches the `--trusted-checkpoint` option already named in the design; high reversibility |
| E. WORM object storage (S3 Object Lock) | Yes, if auditors read the bucket | Yes, for history stored before the rewrite | Storage provider and account control | No portable receipt; auditors read the bucket online | Paid service | Medium; adds cloud infrastructure; low reversibility within the retention period |
| F. Document the limit only | No | No | None added | Not applicable | None | Current state; does not meet EV-R09 |

### Notes per option

**A. Sigstore Rekor.** Rekor v2 reached general availability in October 2025. It supports only the `hashedrekord` and `dsse` entry types. It no longer returns signed timestamps, so clients get time from a separate timestamp authority. Its search index was removed. Inclusion proofs are returned on upload and should be stored with the artifact. Log shard URLs rotate and must not be hard-coded ([Sigstore blog, Rekor v2 GA](https://blog.sigstore.dev/rekor-v2-ga/)). Entries are never mutated or removed ([Sigstore logging overview](https://docs.sigstore.dev/logging/overview/)). Consequences for us:

- The `ledger_id`, sequence numbers, head digests, our public key and the timing of activity would become public permanently.
- Without a search index, detecting a missing newest entry needs a monitor that watches the log for our entries. A bundle alone cannot show it.
- Unverified: whether a `hashedrekord` entry accepts our signature, which is Ed25519 over a 32-byte digest. sigstore-python verifies Ed25519 message signatures against the full input and rejects prehashed input ([sigstore-python changelog](https://github.com/sigstore/sigstore-python/blob/main/CHANGELOG.md)), so the digest would probably have to be logged as the artifact itself. A spike would settle this.

**B. RFC 3161.** A timestamping authority signs a token that binds a submitted hash to a time ([RFC 3161](https://www.rfc-editor.org/rfc/rfc3161)). Only the hash is sent. Sigstore operates a public timestamp authority (same Rekor v2 blog post) and has named freeTSA.org as an existing public one ([Sigstore blog, 2021](https://blog.sigstore.dev/its-ten-o-clock-do-you-know-where-your-private-keys-are-5c869cf53234/)); terms and availability were not checked. A token proves that a checkpoint existed by a time. It does not stop a key holder from timestamping a second, forked history, and it does not reveal truncation, because the newest tokens are dropped together with the newest checkpoints. Long-term validation depends on the TSA certificate's expiry and revocation.

**C. Witness co-signing.** In the C2SP protocol, a log submits each new checkpoint with an RFC 6962 Merkle consistency proof from the previous size. The witness checks it against the latest checkpoint it recorded for that log and returns a timestamped cosignature. A witness keeps only the latest checkpoint per log and accepts only logs whose public keys it is configured with ([tlog-witness](https://github.com/C2SP/C2SP/blob/main/tlog-witness.md)). Checkpoints are signed notes holding an origin, a tree size and a Merkle root ([tlog-checkpoint](https://github.com/C2SP/C2SP/blob/main/tlog-checkpoint.md)). Auditors could also run their own witness, for example [transparency-dev/witness](https://github.com/transparency-dev/witness). Our ledger is a linear hash chain with no Merkle root and no consistency proofs. Adopting C means adding a Merkle tree over event hashes and a second checkpoint format next to the frozen one. ADR 0004 deferred Merkle trees, so that needs its own ADR.

**D. Out-of-band publication.** An auditor copies the newest signed checkpoint, one line of `checkpoints.jsonl` exactly as exported, to a channel the deployment's operators cannot rewrite: an append-only repository the auditors control, a ticket in an auditor-owned system, or an email to an auditor mailbox. At audit time the auditor passes that line to the verifier. The hash chain is the consistency proof: the bundle's recomputed hash at `seq_through` must equal the pinned `head_hash`. Under the assumption that SHA-256 is collision resistant, any change to the canonical content of an event at or before `seq_through` changes that hash. This holds for canonical content, not for raw bundle bytes: a byte change that leaves the canonical encoding equal does not change the hash. The pin constrains bundles checked after it is published, and only as far as the channel is independent. `design.md` lines 47 and 53 already name a `--trusted-checkpoint` option, but `cli.py` implements only `--trusted-key` (line 16).

**E. S3 Object Lock.** In compliance mode, no user, including the account root user, can overwrite or delete a protected object version during its retention period. Governance mode lets users with special permissions override it ([Amazon S3 Object Lock](https://docs.aws.amazon.com/AmazonS3/latest/userguide/object-lock.html)). It protects stored copies but gives no receipt a third party can check offline. Its protection depends on who controls the account. It is a paid service, and the evidence-vault requirements list WORM storage as out of scope. It could later serve as the channel for option D.

**F. Document only.** This is the current state (ADR 0004, `implemented-controls.md`, the `limits` text of `GET /v1/evidence/status`). Truncation and key-holder rewrites stay undetectable.

## Decision

Proposed: adopt anchoring in two phases. This ADR provisions no external service and uses no paid service. Nothing below is implemented.

### Phase 1: out-of-band publication and verifier pinning (option D)

Reasons: it is the only option that detects both target attacks without a new service, dependency or format change. It is a verifier-only change in files the evidence area owns. It can be removed without affecting existing bundles.

```mermaid
flowchart LR
  subgraph DEP["Deployment: operators can change"]
    KEY["signing key file"] --> CP["create_checkpoint"]
    CP --> DB[("events and evidence_checkpoints")]
    DB --> EXP["export_bundle"]
  end
  subgraph AUD["Auditor-controlled: operators cannot change"]
    CH[("append-only publication channel")]
  end
  EXP -- "bundle.zip" --> PUB["auditor copies the newest checkpoint line"]
  PUB --> CH
  EXP -- "bundle.zip at audit time" --> V["ab-verify --trusted-checkpoint (proposed)"]
  CH -- "pinned checkpoint" --> V
```

Proposed verifier option: `ab-verify <bundle> [--trusted-key HEX] [--trusted-checkpoint FILE] [--json]` (not implemented; not run). `FILE` holds one checkpoint object, `{"body": {...}, "signature": "hex"}`, as written in `checkpoints.jsonl`. The proposed browser verifier would accept the same pin. The current CLI has no `--trusted-checkpoint` option. Rules, checked in order:

| Check | Result on failure |
|-------|-------------------|
| `FILE` parses as one checkpoint object | Exit 2, malformed input |
| Its signature verifies over `SHA-256(JCS(body))`, with `--trusted-key` if given, otherwise with the key `keys.json` lists for its `key_id`. This catches a corrupted pin; trust in the pin comes from the channel. | Exit 1, "trusted checkpoint signature invalid" |
| `body.ledger_id` equals the manifest's `ledger_id` | Exit 1, "trusted checkpoint is for a different ledger" |
| The bundle is contiguous and contains the event at `seq_through` | Bundle ends earlier: exit 1, "bundle ends before trusted checkpoint (possible truncation)". Non-contiguous bundle, or range starting after `seq_through`: exit 1, "trusted checkpoint not checkable for this bundle" |
| The recomputed event hash at `seq_through` equals `head_hash` | Exit 1, "history differs from trusted checkpoint" |

A requested check is never skipped silently: if the comparison cannot be made, verification fails. A match also anchors the start of a range export, because the pinned head commits to every earlier event and to the range's first `prev_hash`.

Proposed report addition (additive; `key_trust` is unchanged, so key trust and history anchoring are reported separately):

```json
{"key_trust": "bundle_supplied", "anchoring": {"status": "matched", "source": "trusted_checkpoint", "seq_through": 400, "events_after_anchor": 37}}
```

Proposed CLI and UI example (not implemented or run): `ab-verify bundle.zip --trusted-checkpoint pin.json --json` with no `--trusted-key` would return the fields above for a matching pin. With no independently supplied browser key, the UI would say "Checkpoint matched through event 400; 37 events after the pin. Signing key supplied by the bundle, not independently trusted." `anchoring.status=matched` describes checkpoint coverage only. Without a separately supplied key, `key_trust` remains `bundle_supplied` in both interfaces. The pin alone never grants an "Independently verified" verdict. A supplied key must still pass the existing checks.

`events_after_anchor` counts bundled events after the anchored checkpoint. Truncation or a key-holder rewrite of those events remains undetectable, and the text output says so. Events after the bundle's last signed checkpoint are unsigned, so anyone holding the bundle can rewrite or extend that tail without the key. Without `--trusted-checkpoint`, `anchoring.status` would be `none`, a warning says the history is not anchored, and today's behavior is otherwise unchanged.

### Phase 2: automatic receipts (later, separate ADR after a spike)

Preferred direction: witness co-signing (option C). It is the only option in which an independent party checks append-only growth when the anchor is made, and its cosignatures can be checked offline. It needs a Merkle layer, so it needs its own ADR. RFC 3161 tokens (option B) are an optional complement for trusted time. Rekor (option A) is not chosen now: it makes ledger metadata public permanently, needs a monitor to detect a missing entry, and its fit with our Ed25519-over-digest signature is unverified.

### Format impact (proposed only)

- Phase 1 changes nothing in the bundle, the service or the frozen files. The pin is an existing `checkpoints.jsonl` line.
- Phase 2 receipts would live in a new optional top-level file `anchors.jsonl`, listed in `manifest.files` with its SHA-256. One line per receipt: `{"v": 1, "kind": "rfc3161 | tlog-witness | rekor", "seq_through": 400, "checkpoint_digest": "hex", "receipt": "base64", "obtained_at": "informational"}`. `checkpoint_digest` is `SHA-256(JCS(body))`, the exact signed message, so no new canonical form is needed. Receipts are never added to the checkpoint body, because that would change the signed bytes. A witness cosigns a Merkle-root note, not our digest; the phase 2 ADR defines that mapping.
- Each obtained receipt would also be appended as a ledger event (proposed type `evidence.anchored` with `seq_through`, `checkpoint_digest`, `kind` and the receipt's SHA-256). A contiguous export whose `anchors.jsonl` was removed would then show anchored events without receipts and fail. New event types are listed in the implementing pull request (`parallel-development.md` section 10).
- Compatibility: `manifest.format` stays 1. Both ZIP readers load top-level entries and reject nested paths (`verify.py` lines 164 to 168; `zip.ts` lines 38 to 42). Today the verifiers check the four known files and make no anchoring claim. Test a top-level `anchors.jsonl` with both old verifiers before relying on compatibility. Under the proposal, an unpinned bundle without receipts reports `anchoring.status=none`.

### Failure handling

| Situation | Behavior | Reasoning |
|-----------|----------|-----------|
| Publication channel unavailable or publisher absent (phase 1) | The gateway keeps running. The publisher retries. The gap shows as `events_after_anchor` at the next verification. | Anchoring is retrospective. Local signing is already fail-closed through the readiness gate. Stopping all agent work for a manual step costs availability and adds no integrity at call time. |
| Anchor service unavailable (phase 2) | The anchoring job runs outside the ledger lock and the request path, with timeouts and bounded retries with backoff and jitter. Failures are recorded as events and as a metric (proposed `ab_checkpoint_anchor_age_seconds`). A readiness gate on anchor age is optional, default off (open question 4). | Same as above, and consistent with `signing_stale` in `service.py`. |
| Pin or receipt fails verification | Exit 1 with the reason. Never downgraded to a warning. | Fail closed on verification claims. |
| Pin requested but not checkable | Exit 1. | The auditor asked for the check. |
| Pin or receipt file malformed | Exit 2. | Matches the existing exit codes. |
| No anchor supplied | `status: none` plus a warning. | No claim is made. |
| Clock trust | `created_at` comes from the service clock (`service.py` line 50) and stays informational. Pinning uses only sequence numbers and hashes. A TSA time would be compared with `created_at` and the difference reported. The TSA certificate comes from outside the bundle. | The service clock belongs to the party under audit. |

### Operations (phase 1)

- **Who publishes.** An operator with the `auditor` role exports a bundle (`POST /v1/evidence/exports` allows `auditor` and `admin`) and copies the last line of `checkpoints.jsonl`. The publisher should not hold database superuser rights or read access to the key file. This separation is organizational; the software cannot enforce it.
- **Where.** A channel the auditors control, with each entry's date and publisher recorded. `GET /v1/evidence/status` is not a substitute: it returns the last checkpoint's `seq_through`, `key_id` and `created_at`, but not its `head_hash` or signature.
- **Cadence (proposed default).** At least daily while there is activity, for every bundle handed to a third party, immediately before and after a key rotation, and when an incident is suspected. The detection window is everything after the newest published checkpoint. Auditors alert on a missed publication, since an attacker can stop publications but cannot remove ones already made.
- **Key rotation (T-EV-20, owner Hamza).** The task T-EV-20 is Hamza's; the test file `apps/api/tests/integration/test_key_rotation.py` is Gulshair's. Proposal: sign a final checkpoint with the old key immediately before switching, and publish it together with the new public key. Retired keys stay in `keys.json` with `retired_at` (`service.py` lines 162 to 167), so old pins stay verifiable. `--trusted-key` accepts one key today, so a bundle that spans a rotation fails with "checkpoint key differs from trusted key". Rotation needs a way to pass several trusted keys. After a suspected compromise, checkpoints published before the compromise time remain valid anchors for the history they cover.

## Consequences

Positive:

- Phase 1 would turn tail truncation and key-holder rewrites at or before the newest pin into verification failures, for bundles checked after the pin is published and only as far as the publication channel is independent. It would not detect a rewrite made before the pin was copied from the audited system's export. It would not change the service, the bundle format, `canonical.py` or `chain.py`.
- No service, cost or new dependency. Not passing the option leaves behavior as today, so it is reversible.

Negative and limits:

- The guarantee depends on people following the procedure and on the channel's independence.
- Events after the newest pin remain open to undetected truncation or rewrite. A key holder can still sign false new events.
- Withholding events from an export remains undetected.
- Whoever holds pins or receipts learns the `ledger_id`, sequence numbers and checkpoint timing.

Must be tested before any anchoring claim is made (phase 1):

- A matching pin passes. A bundle truncated below the pin fails. A history rewritten and re-signed with the same key fails at `seq_through`. A pin from another ledger fails. A pin with a bad signature fails. A non-contiguous bundle with a pin fails as not checkable. A malformed pin exits 2.
- The Python and TypeScript verifiers agree on new shared vectors. In the proposed CLI and UI, test a matching pin with no external key (`matched`, `key_trust=bundle_supplied`, no independent verdict), with a matching independently supplied key, and with a wrong key (verification fails despite the pin).
- `test_truncation_after_last_checkpoint_is_documented_limit` keeps passing, because the limit remains when no pin is given.
- Only after those tests pass: request that each file's owner update the evidence limits in `implemented-controls.md`, the attack matrix in `design.md` section 7 and the `limits` text of the status route. Edits to Hamza's files, such as the status route's `limits` text in `routes.py`, are requests to Hamza, not changes this ADR schedules.

## Open questions for Hamza

1. Do you accept the phased approach and the fail-closed pin rules, including failing when a pin cannot be checked?
2. Key rotation (T-EV-20): will rotation sign a final checkpoint with the old key, accept several trusted keys, and record a suspected compromise time?
3. Phase 2: is adding a Merkle layer for witness co-signing acceptable in a later ADR, or should phase 2 stop at RFC 3161 tokens?
4. Phase 2: should a readiness gate on anchor age exist, and should it default to off?
5. Is the proposed event type `evidence.anchored` and its payload acceptable?
6. Correction requested in `parallel-development.md` line 85 (your file): replace "Ed25519 over the canonical bytes of the checkpoint body" with "Ed25519 over SHA-256 of the canonical bytes of the checkpoint body (`SHA-256(JCS(body))`, see ADR 0006)".

## Out of scope

- Compromised host kernel, compromised signing-key custody and side channels. Anchoring narrows what a key holder can change undetected; it does not protect the key.
- Export completeness (withholding), legal admissibility, HSM or KMS custody, selective disclosure.
- Provisioning or paying for any external service.

## References

- ADR 0004 and the evidence-vault design are the format sources: [`0004-evidence-format-and-integrity.md`](0004-evidence-format-and-integrity.md), [`design.md`](../../.kiro/specs/evidence-vault/design.md), [`requirements.md`](../../.kiro/specs/evidence-vault/requirements.md).
- External sources, checked on 2026-12-24: [Rekor v2 GA](https://blog.sigstore.dev/rekor-v2-ga/), [Sigstore logging overview](https://docs.sigstore.dev/logging/overview/), [sigstore-python changelog](https://github.com/sigstore/sigstore-python/blob/main/CHANGELOG.md), [RFC 3161](https://www.rfc-editor.org/rfc/rfc3161), [C2SP tlog-witness](https://github.com/C2SP/C2SP/blob/main/tlog-witness.md), [C2SP tlog-checkpoint](https://github.com/C2SP/C2SP/blob/main/tlog-checkpoint.md), [transparency-dev/witness](https://github.com/transparency-dev/witness), [Amazon S3 Object Lock](https://docs.aws.amazon.com/AmazonS3/latest/userguide/object-lock.html). Facts about external systems are paraphrased from the sources linked above.

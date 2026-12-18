# Cryptographic Evidence Vault (Module 11): Tasks

Nothing started. Check only after implementation and passing CI. Slice tasks first (M3a, M4, M8), P1 tasks after the slice exits.

## Slice

- [ ] T-EV-01 Canonical JSON wrapper, RFC 8785 vectors, no-float envelope check. Verify: EV-08.
- [ ] T-EV-02 Envelope model, genesis, chain functions. Verify: EV-01.
- [ ] T-EV-03 Checkpoint model, signing, verification, key loading with mode check. Verify: EV-02.
- [ ] T-EV-04 `packages/verifier` CLI, report schema, exit codes. Verify: EV-03 clean-venv install and import scan.
- [ ] T-EV-05 Tamper corpus and unsigned-tail reporting. Verify: EV-04, EV-10.
- [ ] T-EV-06 Migrations for ledger tables, trigger, roles. Verify: EV-06.
- [ ] T-EV-07 Appender with advisory lock inside caller transaction. Verify: EV-05, EV-09.
- [ ] T-EV-08 Checkpoint scheduler and readiness coupling. Verify: integration tests with induced signer failure.
- [ ] T-EV-09 Export builder (range and task scopes), manifest, deterministic zip. Verify: verifier accepts real exports.
- [ ] T-EV-10 Evidence UI: status, export dialog, limits statement. Verify: EV-11 Playwright, axe.
- [ ] T-EV-11 Self-check job and alert. Verify: induced corruption in a test database raises the alert.
- [ ] T-EV-12 Throughput and verification benchmarks. Verify: NF-03, NF-04 reported.
- [ ] T-EV-13 Docs: evidence format spec and attack matrix in `docs/security/`. Verify: docs validation.

## P1

- [ ] T-EV-20 Key rotation. Verify: EV-07.
- [ ] T-EV-21 Second-language verifier (TypeScript) cross-check on shared test vectors. Verify: both verifiers agree on the corpus.
- [ ] T-EV-22 In-browser verification with WebCrypto. Verify: Playwright against a real export.
- [ ] T-EV-23 External checkpoint anchoring design and ADR. Verify: ADR reviewed.

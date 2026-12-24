# Cryptographic Evidence Vault (Module 11): Tasks

Nothing started. Check only after implementation and passing CI. Slice tasks first (M3a, M4, M8), P1 tasks after the slice exits.

## Slice

- [x] T-EV-01 Canonical JSON wrapper, RFC 8785 vectors, no-float envelope check. Verify: EV-08. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] T-EV-02 Envelope model, genesis, chain functions. Verify: EV-01. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] T-EV-03 Checkpoint model, signing, verification, key loading with mode check. Verify: EV-02. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] T-EV-04 `packages/verifier` CLI, report schema, exit codes. Verify: EV-03 clean-venv install and import scan. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] T-EV-05 Tamper corpus and unsigned-tail reporting. Verify: EV-04, EV-10. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] T-EV-06 Migrations for ledger tables, trigger, roles. Verify: EV-06. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] T-EV-07 Appender with advisory lock inside caller transaction. Verify: EV-05, EV-09. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] T-EV-08 Checkpoint scheduler and readiness coupling. Verify: integration tests with induced signer failure. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50265210850)
- [x] T-EV-09 Export builder (range and task scopes), manifest, deterministic zip. Verify: verifier accepts real exports. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] T-EV-10 Evidence UI: status, export dialog, limits statement. Verify: EV-11 Playwright, axe. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50234961320)
- [x] T-EV-11 Self-check job and alert. Verify: induced corruption in a test database raises the alert. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)
- [x] T-EV-12 Throughput and verification benchmarks. Verify: NF-03, NF-04 reported. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50265210850)
- [x] T-EV-13 Docs: evidence format spec and attack matrix in `docs/security/`. Verify: docs validation. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/50232852680)

## P1

- [ ] T-EV-20 Key rotation. Verify: EV-07.
- [x] T-EV-21 Second-language verifier (TypeScript) cross-check on shared test vectors. Verify: both verifiers agree on the corpus: web unit tests with `AB_REQUIRE_AGREEMENT=1` and `scripts/check_vitest_agreement.py` report 82 vectors, 83 checks (81 same result, 1 documented difference `zip-bzip2`: Python verifies bzip2 entries, the browser reports unsupported; 1 coverage), 323/323 web unit tests passed, 0 skipped. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/51594658849)
- [x] T-EV-22 In-browser verification with WebCrypto (`/app/evidence/verify`, offline, no upload). Verify: Playwright `evidence-verify.spec.ts` against a real export (6 tests; 83/83 Playwright passed on develop). (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/51594658849)
- [x] T-EV-23 External checkpoint anchoring design and ADR. Verify: ADR reviewed. ADR 0006 was reviewed by the maintainer on 2026-12-24; it stays `proposed` with open questions (multiple trusted keys across rotation, pin wording), and nothing in it is implemented. (CI: https://github.com/developerswp18-creator/agent-boundary/actions/runs/51594658792)

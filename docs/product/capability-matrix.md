# Capability Matrix

State means verified implementation. The machine-readable source of truth is [`capability-status.json`](capability-status.json), which the narrative site reads at build time so it cannot claim more than this table. `backend verified` means automated tests passed in CI for that module's backend; it does not mean the module is complete.

| # | Module | Priority | In first vertical slice | Depends on | Spec | State |
|---|--------|----------|-------------------------|------------|------|-------|
| 01 | Universal AI Agent and MCP Gateway | P0 | Yes, full | 02, 04, 11 | `gateway` | backend verified |
| 02 | Task-Bound Authorization Engine | P0 | Yes, full | 03 (ceiling), 11 | `authorization` | backend verified |
| 03 | Visual Policy Studio | P0 | API, JSON editor, test runner and visual composer. Monaco editor UI follows. | 04, 11 | `policy-studio` | in progress |
| 04 | Runtime Guardrail Engine | P0 | Yes: path and table guards, size and label checks | none (pure core) | `guardrails` | backend verified |
| 05 | Cross-Tool Data Lineage | P1 | No. Events carry labels so lineage can be added | 01, 04, 11 | not yet written | not started |
| 06 | Human Authorization Center | P0 | Yes, full | 01, 02, 04, 11 | `human-authorization` | backend verified |
| 07 | Isolated Execution Environment | P1 | No | 01, container runtime | not yet written | not started |
| 08 | Real-Time Command Center | P0 | Minimal: timeline, tasks, call detail, approvals, health, evidence | 11 (events) | `command-center` | in progress |
| 09 | Boundary Verification Laboratory | P1 | No. CI property tests exist from the start | 01, 02, 04 | not yet written | not started |
| 10 | Execution Replay and Policy Time Machine | P1 | No. Decision inputs are stored so replay is possible | 04, 11 | not yet written | not started |
| 11 | Cryptographic Evidence Vault | P1 (slice minimum) | Hash chain, signed checkpoints, export, standalone verifier | none | `evidence-vault` | backend verified |
| 12 | Restricted AI Security Analyst | P2 | No | 01, 11, model provider (needs approval) | `security-analyst` | in progress: implemented and CI-tested with a scripted model, off by default; live model not verified |
| N | Cinematic narrative site | P0 parallel track | No (separate app route) | design system | `landing-narrative` | in progress |
| S | Core vertical slice (integration spec) | slice | Yes | all slice modules | `core-slice` | verified in CI (38 of 38 tasks) |

Specs for modules 05, 07, 09, 10, 12 are deferred until the slice works, because their designs depend on lessons from it. Their requirements, criteria and limits are already defined in [`product-requirements.md`](product-requirements.md) and [`acceptance-criteria.md`](acceptance-criteria.md).

## Slice versus later scope of module 11

| Capability | Slice | P1 |
|------------|:-----:|:--:|
| Hash chain with JCS and SHA-256 | yes | |
| Ed25519 signed checkpoints | yes | |
| Export bundle and offline verifier CLI | yes | |
| UPDATE/DELETE protection for the app role | yes | |
| Key rotation | | yes |
| External checkpoint anchoring | | option |
| In-browser verification | | yes |
| Per-task selective export with Merkle proofs | | option |

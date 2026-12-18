# Cryptographic Evidence Vault (Module 11): Requirements

Status: draft for review. Slice minimum plus P1 extensions. Criteria: EV-01..EV-11, E2E-04. Decision record: ADR 0004.

## Problem

Operator-controlled logs are not credible evidence. A third party needs a way to check what the system recorded without trusting the running system.

## Users

`auditor` exports and verifies. Any third party may verify with the standalone tool. Operators see chain status.

## Requirements (EARS)

| ID | Requirement | Phase | Criteria |
|----|-------------|-------|----------|
| EV-R01 | Every event shall be appended to a single ledger with gap-free sequence and a SHA-256 hash chain over JCS-canonical envelopes. | slice | EV-01, EV-05, EV-08 |
| EV-R02 | The system shall sign checkpoints with Ed25519 every 100 events, after 5 s of idle following activity, and on export. | slice | EV-02 |
| EV-R03 | The system shall export a bundle with events, checkpoints, public keys and a manifest of file hashes. | slice | EV-03 |
| EV-R04 | A standalone verifier shall verify a bundle offline with only its own dependencies. | slice | EV-03, EV-04, EV-10 |
| EV-R05 | The database role used by the application shall not be able to update or delete events. | slice | EV-06 |
| EV-R06 | If an event cannot be appended, then the originating operation shall not proceed. | slice | EV-09 |
| EV-R11 | Overdue checkpoint signing shall fail readiness and deny new calls. | EV-12 |
| EV-R07 | The UI and documentation shall state that the vault is tamper-evident and not immutable, with the limits. | slice | EV-11 |
| EV-R08 | The system shall support key rotation with retired keys remaining verifiable. | P1 | EV-07 |
| EV-R09 | The system shall support optional external anchoring of checkpoints. | P1 option | none yet |
| EV-R10 | The UI shall offer in-browser verification using WebCrypto. | P1 | none yet |

## Frontend

Evidence page: ledger length, last checkpoint with age, chain status computed by the backend verifier job (labeled as the service's own self-check, not independent), export dialog with scope (task or sequence range), download, a plain-language statement of limits, and instructions to verify offline with the standalone tool. A "verify here" feature is P1 and is labeled as running in the browser.

## Out of scope

Legal admissibility claims, WORM storage, HSM custody (documented as options), selective disclosure proofs.

## Definition of done

EV-01..EV-06, EV-08..EV-11 pass in CI. V-01 and V-13 executed with real exports. Verifier installs in a clean virtual environment in CI.

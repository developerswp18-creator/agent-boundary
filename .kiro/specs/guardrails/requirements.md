# Runtime Guardrail Engine (Module 04): Requirements

Status: draft for review. Criteria: GR-01..GR-11. Policy model: ADR 0003, `policy-studio` design section 1.

## Problem

A grant states what a task may attempt. Each call must still be checked against its arguments, resources and the data it returns.

## Requirements (EARS)

| ID | Requirement | Criteria |
|----|-------------|----------|
| GR-R01 | The evaluator shall be a pure function of (policy IR, decision input) with no I/O, clock, randomness or network. | GR-03 |
| GR-R02 | The evaluator shall deny when no rule permits, when any deny rule matches, or when an error occurs. | GR-01, GR-02, GR-04 |
| GR-R03 | A matching `require_approval` rule shall yield `require_approval` unless a bound approved approval is supplied in the input, in which case it counts as an allow. | HA-01, HA-03 |
| GR-R04 | Path arguments shall be canonicalized and contained before evaluation. | GR-05 |
| GR-R05 | Database arguments shall be validated against the catalog allow-list before evaluation, and no identifier shall be interpolated into SQL unvalidated. | GR-06 |
| GR-R06 | After execution, the engine shall enforce result size, label and redaction rules and shall record a linked post decision. | GR-07 |
| GR-R07 | Each decision shall store its input, policy version, IR hash and evaluator version. | GR-08 |
| GR-R08 | Policy and guardrail code shall not import an LLM client. | GR-10 |
| GR-R09 | If the guardrail pipeline, evaluator or ledger is unavailable, the system shall deny. | GR-11 |
| GR-R10 | The evaluator shall meet the decision-time target on a 200-rule policy. | GR-09 |

## Frontend

Decision explanation panel on the call detail page: outcome, matched rule ids and descriptions, normalized arguments, grant constraints that applied, policy version and hash, evaluator version, and a link to the evidence sequence. A "re-evaluate with stored input" action (read-only) that calls the evaluator and shows whether the outcome reproduces.

## Out of scope

Content classification, secret detection in free text, ML-based filters, rate-based anomaly detection beyond the alert rules in `command-center`.

## Definition of done

GR-01..GR-11 pass in CI, property tests included. Benchmark GR-09 reported. V-02 and V-07 executed.

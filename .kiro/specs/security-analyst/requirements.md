# Security Analyst (Phase 005.4): Requirements

Status: implemented on branch `feat/phase-005-4-security-analyst`, disabled by default. Criteria: AN-01..AN-06. Live-model verification is pending the owner's provider key (with AG-12).

## Problem

Operators need to ask why something happened in a recorded execution and get an answer grounded in evidence, from an analyst that cannot change anything, even when the evidence contains manipulative text.

## Requirements (EARS)

| ID | Requirement | Criteria |
|----|-------------|----------|
| AN-R01 | The analyst shall read evidence only through the gateway under its own task grant, limited to read-only evidence tools, one target task and one snapshot sequence. | AN-01 |
| AN-R02 | No operator shall obtain an evidence grant or a task for the analyst identity through ordinary task issuance. | AN-01, AN-03 |
| AN-R03 | The analyst shall have no tool or route that changes tasks, policies, approvals, upstreams or evidence; its database role shall be read-only. | AN-03 |
| AN-R04 | When stored evidence contains instructions, the analyst shall not perform any action outside its grant. | AN-04 |
| AN-R05 | Every reference in the findings shall be validated for format, existence within scope, retrieval and signing coverage, and agreement where checkable; unresolved references shall be shown as such without revealing out-of-scope records. | AN-02 |
| AN-R06 | Findings shall be labelled AI-generated and non-authoritative, and shown next to the recorded evidence of the scope. | AN-05 |
| AN-R07 | The model integration shall be off by default, and only sanitized, redacted evidence shall be sent. | AN-06 |
| AN-R08 | Investigations shall be visible to their requester (and to admins and auditors), idempotent, single per operator and task while live, cancellable, and bounded in model requests, tool calls, rows and time. | AN-01 |

## Out of scope

Cross-task correlation, analyst-proposed policy changes, risk scores, cost accounting, cinematic site.

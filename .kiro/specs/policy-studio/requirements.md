# Visual Policy Studio (Module 03): Requirements

Status: draft for review. Criteria: PS-01..PS-08. ADR 0003 defines the policy model decision.

## Problem

Policy as hand-written text is hard to review, test and explain.

## Users

`policy_author` composes and tests. `policy_publisher` publishes and activates. Approvers and auditors read.

## Requirements (EARS)

| ID | Requirement | Criteria |
|----|-------------|----------|
| PS-R01 | The system shall represent policies as typed, versioned JSON documents with a published schema. | PS-01 |
| PS-R02 | When a document is submitted, the system shall validate it and return errors with JSON pointers. | PS-01 |
| PS-R03 | The compiler shall produce a deterministic IR and hash. | PS-02 |
| PS-R04 | Published versions shall be immutable and numbered. Activation and rollback shall be events. | PS-03 |
| PS-R05 | The analyzer shall report shadowed, unreachable and overlapping rules, and shall report "not analyzable" for constructs outside its decidable subset. | PS-04 |
| PS-R06 | The test runner shall run saved cases through the production evaluator. | PS-05 |
| PS-R07 | The visual composer shall edit the same document and round-trip losslessly. | PS-06 |
| PS-R08 | Author and publisher roles shall be enforced. Activation shall be refused when validation fails. | PS-07, PS-08 |
| PS-R10 | A policy with zero saved tests shall be reported as not tested and shall not satisfy a test gate. | PS-09 |
| PS-R09 | The data catalog (labels on tables, columns and path prefixes) shall be part of the policy document. | GR-07 |

## Frontend

Slice: Monaco editor with the JSON schema bound for inline validation, a panel for validation and conflict results, test case table with run button and per-case expected versus actual, version list with diff, publish and activate actions with confirmation. P0 follow-up: React Flow canvas where rules are nodes (match, conditions, effect), ELK auto-layout, keyboard-operable, and a synchronized JSON view. Keyboard and screen-reader alternatives to drag and drop are required.

## Out of scope

Rego authoring, policy inheritance across organizations, user-defined code in policies, natural-language policy generation.

## Definition of done

PS-01..PS-08 pass in CI. The visual composer round-trip passes. V-05 executed.

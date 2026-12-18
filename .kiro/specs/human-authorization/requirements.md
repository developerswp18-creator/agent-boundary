# Human Authorization Center (Module 06): Requirements

Status: draft for review. Criteria: HA-01..HA-10, E2E-03.

## Problem

Some actions need a human decision, and that decision must apply to exactly what the human saw.

## Users

`approver` decides. `task_issuer` is excluded by default for tasks they created. Agents retry after approval.

## Requirements (EARS)

| ID | Requirement | Criteria |
|----|-------------|----------|
| HA-R01 | When the evaluator returns `require_approval`, the system shall create a pending approval and return `approval_required` with its id. | HA-01 |
| HA-R02 | The approval shall bind task id, tool, `args_hash`, `grant_hash` and policy version. | HA-01, HA-04 |
| HA-R03 | Only an `approver` who did not create the task shall decide, unless the instance setting permits otherwise. | HA-02 |
| HA-R04 | When approved, the approval shall be consumable by one subsequent call whose binding matches (including policy version), after re-evaluation with current state. | HA-03, HA-07 |
| HA-R05 | Approvals shall expire (default 10 minutes, maximum 1 hour). | HA-05 |
| HA-R06 | Rejection shall be final for that binding until a new request is created after the rejection TTL. | HA-06 |
| HA-R07 | Concurrent decisions shall resolve to exactly one. | HA-08 |
| HA-R08 | The approval screen shall show exact arguments, rule, task, budget and expiry. | HA-09 |
| HA-R09 | Requests, decisions, expiry and consumption shall be evidence events with operator identity. | HA-10 |
| HA-R10 | Revoking or expiring a task shall cancel its pending and approved approvals. | AZ-04 |

## Frontend

Inbox with pending count badge (from stream), detail page with arguments rendered as read-only formatted JSON, differences from the grant constraints highlighted, rule and policy version, buttons Approve and Reject with required reason for reject, expiry countdown from server time, confirmation step stating what will be allowed and for how long. Keyboard operable. History tab with past decisions.

## Out of scope

Multi-approver quorum, delegation, notification channels, mobile push.

## Definition of done

HA-01..HA-08, HA-10 pass in CI with the race test. HA-09 passes in Playwright. V-04 executed and recorded.

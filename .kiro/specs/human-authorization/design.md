# Human Authorization Center (Module 06): Design

Shared: `approvals` table, approval state machine, events, call pipeline in `core-slice/design.md`.

## 1. Binding

`binding_hash = SHA-256(JCS({task_id, tool, args_hash, grant_hash, policy_version_id}))`. `args_hash` is computed from the normalized arguments in pipeline step 4, so cosmetic variation cannot be used to bypass or to reuse. The evaluator recomputes the binding from the live call and compares with the approval's stored binding (`guardrails` design section 2).

Policy version is part of the binding. If the active policy changes between approval and retry, the binding no longer matches, and a new approval is required. This is deliberate: the approver reviewed a rule set that no longer governs. For an approval whose binding matches, re-evaluation still runs with current state such as budget and time, and a current deny prevails (HA-07).

## 2. Flow

1. Pipeline step 6 receives `require_approval`. In the same transaction as the decision, insert the approval (`pending`, `expires_at = now + ttl`, `origin_call_id`), event `approval.requested`. The unique partial index on `binding_hash` for live states makes duplicate requests idempotent: a second identical call while pending returns the same `approval_id` and does not create another.
2. Agent gets `approval_required {approval_id, expires_at}`.
3. Approver opens `GET /v1/approvals/{id}`, then `POST /v1/approvals/{id}/decision {decision: approve|reject, reason}` with CSRF and role check. Update is `UPDATE approvals SET state=:s, decided_by=:op, decided_at=now() WHERE id=:id AND state='pending' AND expires_at > now() RETURNING *`. Zero rows: 409 conflict with current state (HA-05, HA-08). Event `approval.decided`.
4. Agent retries the identical call. Pipeline step 6 looks up an `approved` approval by binding hash. If found: `UPDATE approvals SET state='consumed', consumed_by_call_id=:call, consumed_at=now() WHERE id=:id AND state='approved' AND expires_at > now() RETURNING id`. If a row is returned, `approval.present=true` goes into the evaluator input. Zero rows (consumed concurrently or expired): treated as no approval, normal `require_approval` path (HA-03).
5. The evaluator re-evaluates with current state (HA-07). A deny that matches now, for example from a changed budget or time condition, yields deny. In that case the approval was already consumed in the transaction, which is intentional: consumption is part of the same transaction as the decision and is recorded, so an approval cannot be replayed even when the outcome was deny. This is documented behavior.

## 3. Separation of duties

`approvals.decided_by != tasks.created_by` enforced in the service layer and by a database CHECK via a trigger-free constraint using a stored `task_created_by` copy on the approval row. Setting `AB_ALLOW_SELF_APPROVAL=false` by default. When true, the UI and events label the approval `self_approved`.

## 4. Expiry

Lazy: every read and decision query includes `expires_at > now()`. Sweep every 10 s transitions `pending` and `approved` past expiry to `expired` with `approval.expired` events. A task revocation or expiry transitions its live approvals to `cancelled`.

## 5. Security analysis

| Threat | Control |
|--------|---------|
| Approve one thing, execute another | Binding over normalized arguments and context |
| Replay of an approval | Single use, conditional update |
| Race between approvers or retries | Conditional updates and unique index, race tests |
| Rubber-stamping | UI shows exact arguments and the rule. Not a technical control, a limitation |
| Self-approval | Separation of duties default on |
| CSRF on decision | CSRF token and SameSite cookies |
| Approver impersonation | Authenticated session, identity in the event |
| Stale policy | Binding includes policy version, re-evaluation on use |

## 6. Failure modes

Approver disabled while pending: approval remains until expiry but cannot be decided by them. Database failure during consumption: transaction rolls back, call denied `service_unavailable`, approval remains `approved`. Agent never retries: approval expires. Agent retries after expiry: new approval request.

## 7. Observability

`ab_approvals{state}`, `ab_approval_decision_seconds` (request to decision), events listed above, alert rule `approval_backlog` (pending older than 5 minutes).

## 8. Test plan

HA-01 integration. HA-02 role and creator tests. HA-03 consume twice sequentially and concurrently. HA-04 argument mutation corpus (key order, whitespace, extra field, numeric type change). HA-05 injected clock plus live short TTL. HA-06 reject then retry. HA-07 (a) change the active policy version between approval and retry and assert a new approval is required, (b) with the same version, exhaust a state-dependent condition and assert deny. HA-08 100 concurrent decisions from two operators. HA-09 Playwright. HA-10 events present with operator id.

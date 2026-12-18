# Role permissions

Source of truth: the `authz(...)` declaration on each route in `apps/api/src/agent_boundary/api/routes.py`. The server enforces it on every request. `/v1/auth/me` returns the same decisions for the signed-in operator as an `access` map, and the web UI shows or hides navigation and actions from that map; it keeps no role list of its own. The test `test_role_permissions_doc_matches_declarations` fails when this table and the code disagree.

Public (no session): `POST /v1/auth/login`, `GET /v1/health/live`, `GET /v1/health/ready`, `GET /metrics` (answers 404 without the metrics bearer token).

Roles: `admin`, `approver`, `auditor`, `policy_author`, `policy_publisher`, `task_issuer`. `any` means every signed-in operator.

| Route | Allowed roles |
|-------|---------------|
| `POST /v1/auth/logout` | any signed-in operator |
| `GET /v1/auth/me` | any signed-in operator |
| `POST /v1/agents` | admin,task_issuer |
| `GET /v1/agents` | all six roles |
| `POST /v1/upstreams` | admin |
| `GET /v1/upstreams` | admin,auditor,task_issuer |
| `POST /v1/upstreams/tools/{qualified}/pin` | admin |
| `POST /v1/tasks` | task_issuer |
| `GET /v1/tasks` | all six roles |
| `GET /v1/tasks/{task_id}` | all six roles |
| `GET /v1/tasks/{task_id}/calls` | all six roles |
| `POST /v1/tasks/{task_id}/revoke` | task_issuer |
| `GET /v1/calls/{call_id}` | all six roles |
| `POST /v1/calls/{call_id}/re-evaluate` | all six roles |
| `GET /v1/approvals` | admin,approver,auditor,task_issuer |
| `GET /v1/approvals/{approval_id}` | admin,approver,auditor,task_issuer |
| `POST /v1/approvals/{approval_id}/decision` | approver |
| `POST /v1/policies` | policy_author |
| `GET /v1/policies` | all six roles |
| `GET /v1/policies/{pid}` | all six roles |
| `PUT /v1/policies/{pid}` | policy_author |
| `POST /v1/policies/{pid}/validate` | policy_author,policy_publisher |
| `POST /v1/policies/{pid}/tests` | policy_author |
| `POST /v1/policies/{pid}/run-tests` | policy_author,policy_publisher |
| `POST /v1/policies/{pid}/publish` | policy_publisher |
| `POST /v1/policy-activations` | policy_publisher |
| `GET /v1/events` | all six roles |
| `GET /v1/events/stream` | all six roles |
| `GET /v1/metrics/summary` | all six roles |
| `GET /v1/alerts` | all six roles |
| `POST /v1/alerts/{alert_id}/ack` | admin,approver,task_issuer |
| `POST /v1/evidence/exports` | admin,auditor |
| `GET /v1/evidence/status` | all six roles |
| `GET /v1/topology` | all six roles |

## Notes

- Evidence export (`POST /v1/evidence/exports`) is limited to `auditor` and `admin`, as the capability matrix documents. Checked in phase 004.1: the server refuses every other role with 403, and the evidence page explains this instead of showing a button that fails.
- An approver cannot decide an approval for a task they created unless self-approval is configured on.
- Navigation pages need the read route listed here, for example Upstream registry needs `GET /v1/upstreams`, so `policy_author`, `policy_publisher` and `approver` do not see it.
- Hiding a link is a convenience. A direct visit to a hidden page shows a permission page, and the API answers 403 regardless.

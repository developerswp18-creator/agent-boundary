# Role permissions

Source of truth: the `authz(...)` declaration on each route. The server enforces it on every request. `/v1/auth/me` returns the same decisions for the signed-in operator as an `access` map, and the web UI shows or hides navigation and actions from that map; it keeps no role list of its own.

The route tables live in one file per router so that parallel work never edits the same table:

| File | Router | Owner |
|------|--------|-------|
| [permissions/core.md](permissions/core.md) | `apps/api/src/agent_boundary/api/routes.py` | Hamza |
| [permissions/operations.md](permissions/operations.md) | `apps/api/src/agent_boundary/api/routers/operations.py` | Atiya |
| [permissions/evidence.md](permissions/evidence.md) | `apps/api/src/agent_boundary/api/routers/evidence_read.py` | Gulshair |
| [permissions/agent.md](permissions/agent.md) | `apps/api/src/agent_boundary/api/routers/agent.py` | Hamza |
| [permissions/analyst.md](permissions/analyst.md) | `apps/api/src/agent_boundary/api/routers/analyst.py` | Hamza |

The test `test_role_permissions_doc_matches_declarations` reads every file in `permissions/`, fails on a route listed twice, fails when a route is documented in the wrong area file, and fails when the tables and the code disagree.

Row format: `` | `METHOD /path/{param}` | roles | ``, where roles is `all six roles`, `any signed-in operator`, or a comma-separated list without spaces (for example `admin,task_issuer`).

Public (no session): `POST /v1/auth/login`, `GET /v1/health/live`, `GET /v1/health/ready`, `GET /metrics` (answers 404 without the metrics bearer token).

Roles: `admin`, `approver`, `auditor`, `policy_author`, `policy_publisher`, `task_issuer`.

## Notes

- Evidence export (`POST /v1/evidence/exports`) is limited to `auditor` and `admin`, as the capability matrix documents. Checked in phase 004.1: the server refuses every other role with 403, and the evidence page explains this instead of showing a button that fails.
- An approver cannot decide an approval for a task they created unless self-approval is configured on.
- Navigation pages need the read route listed here, for example Upstream registry needs `GET /v1/upstreams`, so `policy_author`, `policy_publisher` and `approver` do not see it.
- Hiding a link is a convenience. A direct visit to a hidden page shows a permission page, and the API answers 403 regardless.

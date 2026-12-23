# Permissions: security analyst

Routes in `apps/api/src/agent_boundary/api/routers/analyst.py` (owner: Hamza). Namespace: `/v1/investigations`.

Row-level rules applied by the handlers: an `admin`, `auditor` or `approver` may investigate any task; a `task_issuer` only tasks they issued (other targets answer 404). Analyst tasks themselves cannot be investigated. The requester sees and cancels their own investigations; `admin` and `auditor` see all; `admin` may cancel any. None of these routes change tasks, policies, approvals, upstreams or evidence; the analyst reads evidence only through the gateway under its own grant.

| Route | Allowed roles |
|-------|---------------|
| `GET /v1/investigations/config` | admin,approver,auditor,task_issuer |
| `GET /v1/investigations/targets` | admin,approver,auditor,task_issuer |
| `POST /v1/investigations` | admin,approver,auditor,task_issuer |
| `GET /v1/investigations` | admin,approver,auditor,task_issuer |
| `GET /v1/investigations/{investigation_id}` | admin,approver,auditor,task_issuer |
| `GET /v1/investigations/{investigation_id}/steps` | admin,approver,auditor,task_issuer |
| `POST /v1/investigations/{investigation_id}/cancel` | admin,approver,auditor,task_issuer |

# Permissions: agent runtime

Routes in `apps/api/src/agent_boundary/api/routers/agent.py` (owner: Hamza). Namespace: `/v1/agent-runs`.

Row-level rules applied by the handlers: a `task_issuer` can start a run only on a task they issued; `admin`, `auditor` and `approver` can read every run, a `task_issuer` only their own (other runs answer 404); a `task_issuer` can cancel their own runs, an `admin` any run.

| Route | Allowed roles |
|-------|---------------|
| `GET /v1/agent-runs/config` | admin,approver,auditor,task_issuer |
| `GET /v1/agent-runs/tasks` | task_issuer |
| `POST /v1/agent-runs` | task_issuer |
| `GET /v1/agent-runs` | admin,approver,auditor,task_issuer |
| `GET /v1/agent-runs/{run_id}` | admin,approver,auditor,task_issuer |
| `GET /v1/agent-runs/{run_id}/steps` | admin,approver,auditor,task_issuer |
| `POST /v1/agent-runs/{run_id}/cancel` | admin,task_issuer |

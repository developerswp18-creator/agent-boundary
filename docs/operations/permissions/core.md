# Permissions: core routes

Routes in `apps/api/src/agent_boundary/api/routes.py` (owner: Hamza).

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
| `GET /v1/policies/schema` | all six roles |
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

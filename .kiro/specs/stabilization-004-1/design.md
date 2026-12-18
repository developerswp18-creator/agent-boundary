# Operational Stabilization (Phase 004.1): Design

See also [role permissions](../../../docs/operations/role-permissions.md), [credentials](../../../docs/operations/credentials.md), [dashboard metrics](../../../docs/operations/dashboard-metrics.md) and [UI states](../../../docs/operations/ui-states.md).

## ST-01 configuration

Root cause: the container entrypoint exported `AB_DATABASE_URL` inside its own process tree. `docker compose exec` starts a new process with only the container's declared environment, so `ab-admin` raised `KeyError: 'AB_DATABASE_URL'`.

Fix: `infra/compose.yaml` declares the non-secret settings (`AB_DB_HOST`, `AB_DB_NAME`, `AB_DB_USER`, paths). One resolver, `runtime_config.py`, builds URLs from components with `sqlalchemy.engine.URL.create`, so reserved characters in passwords are quoted. Privileged roles are refused for runtime and admin commands. Owner access is a separate function used only by `migrate` and `init-db`. Errors are sanitized and exit 2 (configuration) or 3 (refused overwrite).

Rejected: a separate one-shot init service. `up --wait` with a one-shot service is fragile, so the owner password stays in the api container environment. The CLI never reads it for admin commands.

## ST-02 policy editor

`lib/policyEditor.ts` is a pure reducer: selected row, loaded source, editable text, baseline, destination key, Save As flag and a request token. A response whose token is not the latest is ignored. Saving always creates a new draft through `POST /v1/policies`.

## ST-03 permissions

`GET /v1/auth/me` returns `access`, a map from `METHOD route-template` to a boolean, computed by `access_map` from the same route declarations `authz` enforces. `lib/access.ts` binds navigation and actions to route keys. A missing map grants nothing. React Query never retries 4xx. A 401 anywhere goes to sign-in with an explanation; a 403 renders a permission message.

## ST-04 composer layout

`lib/composerLayout.ts`: one column in document order, node sizes from an estimate of text width, fixed gap, so overlap is impossible by construction. Deviation from T-PS-09's "ELK" wording: ELK can reorder nodes, which would misstate evaluation order.

## ST-05 topology

`/v1/topology` returns agents, tasks (limit 50, `truncated` flag), upstreams, tools, `requested_tool` nodes for names that are not registered, and one aggregated `calls` edge per task and tool with an outcome breakdown. The page lays out with ELK in a Web Worker and falls back to the main thread. Filters are applied to graph and tables from one function.

## ST-06 approvals

The API adds agent, task state, deciding operator, server-computed `seconds_remaining`, policy decision and consumption time, keeping the earlier keys. The decision endpoint is unchanged (single use, argument binding).

## ST-07 ranges

`GET /v1/metrics/summary?range=` accepts 15m, 1h, 6h, 24h, 7d (422 `invalid_range` otherwise); `window_minutes` stays for compatibility. Migration 0002 adds an index on `tool_calls(created_at)`.

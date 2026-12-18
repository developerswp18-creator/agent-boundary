# UI States and Data Sources

Every figure and list in the operator UI comes from the API or the event stream. The UI does not compute authority, outcomes or metrics.

| Page | Data source | Permission to see it |
|------|-------------|----------------------|
| Overview | `GET /v1/metrics/summary`, `GET /v1/alerts` | all roles |
| Live timeline | `GET /v1/events/stream`, `GET /v1/metrics/summary` | all roles |
| Tasks | `GET /v1/tasks` | all roles; issuing needs `POST /v1/tasks` |
| Approvals | `GET /v1/approvals` | approver, auditor, admin, task_issuer; deciding needs approver |
| Policies | `GET /v1/policies` | all roles; editing needs policy_author, publishing needs policy_publisher |
| Upstream registry | `GET /v1/upstreams` | admin, auditor, task_issuer |
| Topology | `GET /v1/topology` | all roles |
| Evidence | `GET /v1/evidence/status` | all roles; export needs auditor or admin |
| Health and alerts | `GET /v1/health/ready`, `GET /v1/alerts` | all roles |

The full route list is in [role permissions](role-permissions.md). Navigation shows a page only when `GET /v1/auth/me` reports that the page's read route is allowed.

## States

| State | What the operator sees |
|-------|------------------------|
| Loading | A status line naming what is loading |
| Empty | A sentence explaining why it is empty and what to do |
| Error | A plain title and detail, a reference code in small text, and a retry button only when retrying can help |
| 401 | Redirect to sign-in with "Your session ended" |
| 403 | A permission message. No retry. Direct visits to a hidden page show a permission page |
| 409 | An explanation that someone else changed the record, and a refresh |
| Stale | The last good data stays visible with a notice |
| Disconnected stream | The timeline shows the stream status and resumes from the last sequence number |

## Topology

Graph and tables use one filtered data set, so they always list the same relationships. Line style (solid, dashed, dotted) and node marks (A agent, K task, T tool, U upstream, ! requested name that is not registered) carry meaning in addition to color. A task with a dashed border no longer holds authority; call edges are history. Layout uses ELK in a Web Worker and falls back to the main thread; the page names the engine used.

## Visual composer

Rules appear in evaluation order from top to bottom. The rule list below the graph is the keyboard and screen reader alternative and edits the same document as the JSON editor.

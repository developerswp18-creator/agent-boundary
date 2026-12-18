# Real-Time Command Center (Module 08): Requirements

Status: draft for review. Slice minimum. Criteria: CC-01..CC-10, E2E-05, HA-09.

## Problem

Operators cannot govern agents they cannot see as they act.

## Users

All operator roles (role-filtered). `auditor` read-only.

## Requirements (EARS)

| ID | Requirement | Criteria |
|----|-------------|----------|
| CC-R01 | The backend shall stream persisted events in `seq` order with cursor resume. | CC-01 |
| CC-R02 | The UI shall render only API or stream data and shall show honest empty, loading, error and disconnected states. | CC-02, CC-03, CC-04 |
| CC-R03 | The stream and API shall require an authenticated operator and apply role filters. | CC-05 |
| CC-R04 | Latency and counts shall be computed from persisted records by the backend. | CC-06 |
| CC-R05 | The health panel shall reflect real readiness checks. | CC-07 |
| CC-R06 | The UI shall meet the accessibility criteria, including a keyboard-operable timeline. | CC-08 |
| CC-R07 | Alerts shall be generated and persisted by backend rules over events. | CC-09 |
| CC-R08 | A call detail view shall show decision reasons, inputs and the evidence reference. | CC-10 |
| CC-R09 | The topology view shall be built from registered agents, tasks, tools and upstreams and observed calls only. | CC-02 |
| CC-R10 | Fixture content shall carry the `SYNTHETIC TEST DATA` label wherever displayed. | G-08 |

## Views (slice)

1. **Live timeline:** events with filters (task, type, outcome), pause, jump to latest, keyboard navigation, detail drawer.
2. **Tasks:** list and task page with calls, budget, expiry, approvals.
3. **Call detail:** timeline of the call's states, decision explanation, arguments (normalized), result hash and size, evidence sequence link.
4. **Topology:** React Flow graph of agents, tasks, tools and upstreams; edges weighted by observed call counts and colored by outcome; click opens the filtered timeline. An empty system shows an empty canvas with an explanation.
5. **Approvals:** inbox (see `human-authorization`).
6. **Policy:** see `policy-studio`.
7. **Evidence:** see `evidence-vault`.
8. **Health and alerts:** readiness checks per dependency and upstream, alert list with acknowledge.

## Visual language

Uses the design tokens and motif shared with the narrative (boundary surface, authorized flow, denied flow). Any animation in operational views is driven by a real event and is disabled under reduced motion. No ambient animation implies activity.

## Out of scope

Custom dashboards, saved queries, notification routing, multi-tenant views, historical analytics beyond the stored events.

## Definition of done

CC-01..CC-10, E2E-05 and HA-09 pass in CI with Playwright against the real stack. V-10 executed.

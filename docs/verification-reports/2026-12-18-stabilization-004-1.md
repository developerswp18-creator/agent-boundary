# Phase 004.1 stabilization: findings and verification

Branch `fix/phase-004-1-operational-stabilization`, started from `develop` at `fe66af9`. Results below are from GitHub Actions runs on this branch. Owner-reported baselines (123/143 tasks, core 38/38) were re-measured with `scripts/task_status.py` rather than assumed.

## Root causes

| Item | Cause | Fix |
|------|-------|-----|
| CLI `KeyError: 'AB_DATABASE_URL'` | The entrypoint exported the URL only inside its own process tree. `docker compose exec` sees only declared container environment. | Declared non-secret settings in compose; one resolver builds URLs from components. Confirmed by a real compose test (run 50361324265). |
| Policy saved under the wrong key | The editor's key field defaulted to `default` and "Load document into editor" replaced only the text. | Reducer keeps source, document and destination separate; destination follows the loaded key. |
| Navigation showed unusable pages | A static nav list and role checks written per page. | Server-computed `access` map in `/v1/auth/me`. |
| "forbidden: forbidden" | `ErrorBox` printed `code: message`. | `describeError` maps status to plain text. |
| Overlapping composer nodes, invisible graph controls | Fixed 230x46 boxes with long text, and the default React Flow controls were hidden by the global `button` CSS. | Measured deterministic layout and own labelled toolbar. |
| Topology missing agents and tasks, unregistered tools drawn as tools | The API returned only upstreams, tools and task nodes. | New API shape with `requested_tool` nodes. |
| Approval review lacked context | API returned ids only. | Enriched API and page. |
| Access-log lines failed to format | `RedactingFilter` cleared `record.args`, but uvicorn's access formatter unpacks five values. Found in CI api logs while testing. | The filter redacts each argument and keeps the shape (`test_log_filter_access.py`). |
| Page error on opening an approval | The new page rendered `policy_decision`, an object, as text. Found by the existing Playwright test. | Typed and rendered `.outcome`. |

## Findings that did not need a fix

- Evidence export permission: the server allows only `auditor` and `admin`, matching the capability matrix. The UI now explains this to other roles. Checked by `test_access_map_denies_unprivileged_mutations` and a Playwright test.

## Not reproduced

- `test_budget_is_enforced_under_concurrency` failed once (2 of 3 allowed calls succeeded) in one of six `ci` runs on this branch and passed on re-run with no code change. The cause is unknown. The gateway code was not touched by this phase. It is recorded as an open risk.

## Limitations

- The api container still holds the owner password for start-up migrations (see credentials doc).
- The 200% zoom check uses a 683 px wide viewport at device scale 2, an approximation of browser zoom.
- Overlap checks measure rendered node boxes in Chromium only.
- Topology shows the 50 most recent tasks and says so when more exist.
- Gateway overhead is held in memory per API process and resets on restart.
- Not tested: Firefox and Safari, screen readers, two human reviewers in two browsers (concurrent decisions are covered at API level by earlier tests).

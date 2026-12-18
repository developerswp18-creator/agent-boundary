---
inclusion: always
---

# Definition of Done

## A task is done when

1. Implementation exists and does what the task says, no stubs presented as complete.
2. Tests covering its acceptance criteria exist, including failure and negative-security cases, and **have been run and passed**. Commands and results are reported.
3. Lint, format and type checks pass (once adopted).
4. Inputs are validated at trust boundaries; errors are explicit and fail closed.
5. Documentation and the relevant spec are updated; `tasks.md` is checked only now.
6. No secrets, no fabricated data, no hardcoded operational values.
7. The change is committed in atomic Conventional Commits after inspecting the staged diff.

If a check could not be run (blocked registry, missing PostgreSQL, no container runtime), the task is **not done**. Report it as "implemented, unverified: <reason>".

## A capability module is done when

- Every acceptance criterion in its `requirements.md` has a passing automated test.
- Frontend, backend, persistence (migrated schema), authorization, validation, error handling, observability (events, metrics, traces) and docs all exist for it.
- It runs end to end against real services, not mocks of itself.
- Security considerations in `design.md` have corresponding negative tests; documented limits are visible in `docs/security/`.
- UI meets `design-system.md`: keyboard navigation, reduced-motion alternative, non-WebGL fallback, loading/empty/error states.
- Failure modes in `design.md` are each exercised by at least one test.
- It is merged to `develop` via non-squash merge with green validation.

## A release (`main`) is ready when

- User gives explicit release approval.
- All modules claimed in release notes meet the module criteria; unfinished ones are listed as such.
- Clean-clone build and test instructions in the README were executed successfully.
- Known limitations and unverified assumptions are listed.

## Reporting format after each milestone

Files changed, decisions made, exact validation commands and outcomes, items not run and why, branch status, commit hashes.

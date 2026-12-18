# 0001. Record architecture decisions

- Status: accepted
- Date: 2026-12-18

## Context

The project has many interacting choices (policy engine, evidence format, event delivery, isolation) and is built partly with AI assistance. Decisions need to survive across sessions and be reviewable.

## Options considered

| Option | Correctness | Simplicity | Reversibility | Consistency | Notes |
|--------|-------------|------------|---------------|-------------|-------|
| ADRs in `docs/adr/` | Reviewable in PRs | High | High | Matches docs layout | Chosen |
| Decisions only in specs | Scattered | High | Medium | Mixes decision and design | Rejected |
| Wiki | Outside version control | Medium | Low | Diverges from code | Rejected |

## Decision

Record significant technical decisions as numbered markdown ADRs using `0000-template.md`. Accepted ADRs are superseded, not edited.

## Consequences

Small overhead per decision. Steering requires an ADR before adopting a non-trivial dependency or design.

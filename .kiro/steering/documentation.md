---
inclusion: fileMatch
fileMatchPattern: ["**/*.md", "docs/**", ".kiro/specs/**", "README.md", "CONTRIBUTING.md", "SECURITY.md"]
---

# Documentation

Documentation is part of the deliverable and must be as accurate as the code.

## Truthfulness

- Document what exists and is verified. Mark the rest "planned", "proposed" or "not yet verified".
- No security, performance or compliance claim without a test or measurement and stated assumptions.
- Update docs in the same change as the behavior they describe. Stale docs are defects.

## Where things go

| Content | Location |
|---------|----------|
| Project overview, status, quickstart | `README.md` |
| Contribution process | `CONTRIBUTING.md` |
| Vulnerability reporting | `SECURITY.md` |
| System architecture, data flow, diagrams | `docs/architecture/` |
| Architecture decisions | `docs/adr/NNNN-title.md` |
| Threat models, trust boundaries, security tests, limitations | `docs/security/` |
| Per-module requirements, design, tasks | `.kiro/specs/<slug>/` |
| API reference | generated from the code's OpenAPI schema, not hand-written |

## Specs

- `requirements.md`: user stories or statements with numbered, testable acceptance criteria; non-goals.
- `design.md`: architecture, data model, state machine, API and event contracts, explicit dependencies, security considerations and threat notes, failure-mode table, observability, test plan.
- `tasks.md`: ordered, small tasks each with a verification step; checkboxes updated only on verified completion.
- Specs are reviewed by the user before implementation.

## ADRs

Use `docs/adr/0000-template.md`. Statuses: proposed, accepted, superseded, rejected. Record context, options considered with trade-offs, decision, consequences. Do not rewrite accepted ADRs; supersede.

## AI-assisted development

Disclosed in `docs/ai-assisted-development.md` and via the `Assisted-by` commit trailer. Do not fabricate authorship, team members or roles.

## Style

Plain language, short sentences, concrete numbers and names. Define terms once and reuse them. Diagrams in Mermaid so they diff in review. Relative links. Every command shown must have been run or be marked untested.

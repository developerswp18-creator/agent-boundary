# Contributing

This project is an early-stage prototype. The rules below apply to every contributor, human or AI. The authoritative detail lives in [`.kiro/steering/`](.kiro/steering/).

## Workflow

1. Read the relevant spec in `.kiro/specs/<slug>/`. Major features need reviewed `requirements.md`, `design.md` and `tasks.md` before implementation.
2. Branch from `develop`: `feat/<slug>-<topic>`, `fix/<topic>`, `docs/<topic>`, `chore/<topic>`, `test/<topic>`, `infra/<topic>`.
3. Make small, atomic commits. Run the relevant validation before each one and inspect the staged diff.
4. Open a pull request into `develop`. Do not open pull requests into `main`; releases are cut from `develop` with maintainer approval.
5. Integration into `develop` uses non-squash merges so commit history is preserved.

## Commit messages

[Conventional Commits](https://www.conventionalcommits.org/): `type(scope): summary`.

Types: `feat`, `fix`, `docs`, `style`, `refactor`, `perf`, `test`, `build`, `ci`, `chore`, `revert`.

Explain why in the body. AI-assisted commits include the trailer `Assisted-by: <tool>`.

## Pull request checklist

- [ ] Linked spec or task, and acceptance criteria met
- [ ] Tests added or updated, run, and results pasted
- [ ] Failure and negative-security cases covered
- [ ] Docs and spec updated, task checkboxes accurate
- [ ] No secrets, fabricated data or hardcoded metrics
- [ ] Anything not run is listed with the reason

## Quality bar

See [`definition-of-done.md`](.kiro/steering/definition-of-done.md). In short: no fake functionality, deny by default, validated inputs, tested behavior, honest documentation.

## Prohibited

Force-pushing shared branches, rewriting published history, backdating commits, committing secrets, fabricating contributor identities, and weakening tests to pass.

## Licensing

No license is selected yet. Do not add one without maintainer approval. Contributions made before a license is chosen will need the owner's confirmation of terms.

# Running the Live Verification Locally (WSL)

```sh
# 1. Start the stack with the Docker engine you will also use for observation
./infra/dev-up.sh
# 2. Get the credentials the stack generated
docker compose --env-file .docker-data/env -f infra/compose.yaml exec -T api cat /data/credentials.tsv > .docker-data/credentials.tsv
chmod 600 .docker-data/credentials.tsv
# 3. Run (host-side tools need uv)
uv sync --all-packages --locked
uv run python tools/live_verify.py --credentials .docker-data/credentials.tsv \
    --report live-report.md --json-report live-report.json
```

Reports are written only to the paths you pass. `live-report*.md|json` are git-ignored patterns you can add locally; they contain no credentials.

## Statuses and exit codes

| Status | Meaning |
|--------|---------|
| PASS | The check ran and its condition held |
| FAIL | The check ran and its condition did not hold |
| SKIPPED | Setup that was already in the required state, so nothing was changed (never used for a verification check) |
| BLOCKED | A prerequisite or a human decision is missing. The check did not run, and nothing was wrongly passed |

Exit code `0` all PASS or SKIPPED, `1` at least one FAIL, `3` at least one BLOCKED and no FAIL.

## Preflight (no application state is changed before it passes)

1. `docker compose` works and the project lists `api` and `postgres` as running. If not, the message points at the usual cause: **a different Docker engine** (for example Windows Docker Desktop versus an engine inside WSL) than the one that started the stack.
2. `compose port api 8000` equals `--base`, so HTTP checks hit the stack Docker observes.
3. `exec` into the `api` container works (needed to read upstream request logs and the public key).
4. Every operator in your credentials file exists in the observed database.
5. After login, the ledger id reported by the API equals the ledger id read from the observed database.

## Repeat runs

- An active policy equal to `infra/dev/policy.json` is reused. A **different** active policy is never replaced unless you pass `--replace-policy`.
- Registered upstreams and unchanged pinned tools are reused. A tool whose schema changed is BLOCKED, since only a human may re-pin it (see the Upstream registry page).
- One agent (`live-verification`) is reused. Each run creates its own tasks and scratch file, and revokes the tasks it created. Appended evidence is never removed.
- CI runs the script twice and fails if the second run replaces the policy or any setup step is not SKIPPED or PASS.

## What this proves and does not prove

It exercises the real stack through public interfaces against **synthetic fixtures** (`SYNTHETIC TEST DATA` rows and files) using real PostgreSQL and real upstream MCP processes. The agent is a small MCP client harness. It is one run on one machine, not proof of production security.

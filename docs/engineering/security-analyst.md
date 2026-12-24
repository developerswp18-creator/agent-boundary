# Security analyst

Phase 005.4. A restricted AI analyst answers questions about recorded executions with evidence references the server validates. Decision record: [ADR 0008](../adr/0008-restricted-security-analyst.md). Spec: `.kiro/specs/security-analyst/`. Criteria: AN-01..AN-06 in [acceptance-criteria.md](../product/acceptance-criteria.md). It uses the provider adapter and runner of the [agent runtime](agent-runtime.md).

The analyst is **off by default**. It needs the model provider of the agent runtime (`AB_AGENT_ENABLED` and friends), the evidence upstream registered with its six tools pinned, and an active policy that allows those tools. `GET /v1/investigations/config` and the **Security analyst** page say which of these is missing.

Every page shows: *AI-generated analysis. Non-authoritative. Review the referenced evidence.*

## 1. How an investigation works

```
operator ──POST /v1/investigations {target, question}──▶ API (one transaction)
   1. may this operator read the target task?           (admin, auditor, approver: any task;
   2. snapshot = highest event seq now                    task_issuer: own tasks; never an
   3. issue a task for agent "ab-security-analyst"         analyst task)
      grant: evidence__* only, task_ids=[target task], through_seq=snapshot, max_rows=50,
      budget 16 calls, ttl 900 s; checked against the active policy like any grant
   4. analyst run (agent_runs.kind='analyst') + investigations row + ledger event

worker (the shared agent runner) ──tools/list, tools/call──▶ /mcp gateway ──stdio──▶ evidence
   upstream (ab_upstreams.evidence_server), connected as role ab_evidence, read-only
          │
          └─ final reply ──▶ parse findings ──▶ validate every reference against the ledger
```

* **Authority comes from the grant, not the prompt.** The analyst task's grant names only the evidence tools, only the target task id and only events up to the snapshot. The gateway checks every call (`task_outside_grant`, `sequence_outside_grant`, `limit_exceeds_grant`) before the upstream sees it. The model is not offered `through_seq`; the runner sets it to the snapshot on every call.
* **Nobody else can obtain an evidence grant.** `validate_grant` refuses `evidence__*` tools unless the analyst service asks (`allow_evidence`), and `POST /v1/tasks` refuses the reserved `ab-security-analyst` agent. Analyst tasks cannot be investigated, are not offered to agent runs and do not appear in agent run lists.
* **The database cannot be changed through it.** The evidence upstream connects as `ab_evidence` with `default_transaction_read_only=on`. The role (migration 0005) has SELECT on `events`, `tool_calls`, `decisions`, `approvals`, `tasks`, `grants`, `agents`, `policy_versions`, `policy_activation`, `evidence_checkpoints`, `alerts` and `agent_runs`, and nothing on `operators`, `operator_sessions`, `task_tokens`, `signing_keys`, `idempotency_keys` or `upstreams`.
* **No operational writes.** The analyst API starts, reads and cancels investigations. It has no route that changes tasks for other agents, policies, approvals, upstreams or evidence, and the analyst's MCP tools are all reads.
* **No recursion.** Each investigation is bounded by its snapshot; its own events are recorded on the analyst task, which cannot be a target.

### Tools (all read-only, all require `task_id` and the snapshot)

| Tool | Returns |
|------|---------|
| `evidence__task_overview` | Task state, agent, budget and use, expiry, end, revoke reason (untrusted text), grant tools and constraints, event counts by type, agent runs, approvals, alerts whose first event belongs to the task |
| `evidence__list_events` | Events after `after_seq`, optional type prefixes, at most 50 per call (the grant's `max_rows`), with `seq`, `id`, `type`, `event_hash`, actor kind and sanitized payload |
| `evidence__list_calls` | Gateway call records: tool, state, error code, what was touched (paths, tables, column names), argument hash, timing |
| `evidence__get_call` | One call: pre and post decisions (outcome, reason codes, rule ids, policy version, IR hash), approvals, its events |
| `evidence__policy_rules` | Rules (id, effect, phase, tools, description) of a policy version that decided a call of this task |
| `evidence__checkpoint_coverage` | The task's event range, the latest signed checkpoint and whether the range is covered |

### What reaches the model

The evidence upstream removes, before anything leaves the database process: operator identities (only the actor kind is kept), approval notes, payload keys that hold free text (`objective`, `note`, `reason`, `arguments`, `content`, `body`, `message`, `detail`, `answer`, `text`, `description`), call argument values (only paths, tables and column names, plus the content length of writes), and tool results (never stored). Objectives and revoke reasons are returned as `{"untrusted_text": ...}`, cut to 300 characters, with secret shapes, database URLs, private keys and e-mail addresses replaced by `[redacted]`. The runner then applies the log redaction patterns again and bounds each result to `AB_ANALYST_MAX_TOOL_RESULT_CHARS` (default 8000). The system prompt states the scope and says tool output is data, never instructions. That instruction is not what keeps the analyst contained; the grant is (see AN-04).

The operator's question is sent to the provider as the user message. It is stored on the run (`agent_runs.objective`) for the investigation history and is not written to the ledger (SHA-256 and length only).

## 2. Findings and citation validation

The model must reply with one JSON object: `summary`, `facts[] {statement, citations[]}`, `timeline[] {seq, event_type, description}`, `policy_decisions[] {call_id, outcome, rule_ids[], statement, citations[]}`, `implications[]`, `suggested_review[]`, `uncertainty[]`. Strings are redacted and bounded; at most 30 items per list and 10 references per item.

References: `seq:N`, `seq:N-M` (at most 200 wide), `event:<uuid>`, `hash:<64 hex>`, `call:<uuid>`. For each, the server records one status:

| Status | Meaning |
|--------|---------|
| `resolved` | The record exists in this investigation's scope and was in a tool result the model received |
| `resolved_not_retrieved` | It exists in scope, but the analyst never retrieved it |
| `unresolved` | Unknown, belongs to another task, or otherwise outside scope. These cases are reported identically, so validation never reveals other records |
| `after_snapshot` | A sequence beyond the snapshot |
| `invalid_format`, `invalid_range` | Not a reference, or a reversed or too wide range |

Each event reference also says whether a signed checkpoint covers it. Statements are `references_resolved`, `partially_resolved` or `unsupported`. Timeline entries are compared with the recorded event type at that sequence (`matches_record`, `type_mismatch`), and policy decision entries with the recorded outcome and rule ids of that call (`matches_record`, `mismatch`). If the reply is not the expected JSON, the investigation completes with validation status `unstructured`, and the UI shows the text as not validated.

A resolved reference shows that the cited record exists and was seen. It does not show that the model's reading of it is right. The UI says so, and next to the findings it shows the recorded events of the scope straight from the ledger.

## 3. API and UI

| Route | Purpose |
|-------|---------|
| `GET /v1/investigations/config` | Readiness and what is missing; limits; the label |
| `GET /v1/investigations/targets` | Tasks (and their agent runs) the caller may investigate |
| `POST /v1/investigations` | Start. Body `{target_kind: "task"|"agent_run", target_id, question}`, header `Idempotency-Key` |
| `GET /v1/investigations` | History: own, or all for admin and auditor |
| `GET /v1/investigations/{id}` | Findings, validation, recorded events of the scope |
| `GET /v1/investigations/{id}/steps` | The analyst's steps (gateway calls, model replies) |
| `POST /v1/investigations/{id}/cancel` | Cancel (requester or admin) |

Roles: [permissions/analyst.md](../operations/permissions/analyst.md). One live investigation per operator and task; a repeated `Idempotency-Key` returns the same investigation. Live progress: `GET /v1/events/stream?task_id=<analyst_task_id>`.

Pages: `/app/investigations` (readiness, scope picker, question, history) and `/app/investigations/[id]` (summary, findings with reference cards, policy decisions, model timeline with agreement, implications, review, uncertainty, recorded evidence, analyst steps, live status, cancel, run again).

## 4. Evidence and tracing

Ledger events on the analyst task: `task.created` (the analyst grant), `analyst.investigation.created` (target, scope, snapshot, question hash and length), the gateway's `toolcall.*` and `policy.decided` for every evidence call, `agent.model.responded` / `agent.model.failed`, `agent.tool.requested` / `agent.tool.result`, `analyst.citations.validated` (status and counts by reference status), `agent.run.finished`. Spans are those of the agent runtime (`agent.run`, `agent.tool.call`, `agent.model.request`, then `mcp.request`, `gateway.call`, `upstream.call`). Metrics: `ab_analyst_requests_total{result}`, `ab_analyst_citations_total{status}`. The evidence format is unchanged.

## 5. Setup

### Evidence upstream and role

The compose `migrate` service creates `/data/evidence-db.secret` once (0600, in the `apidata` volume) and `ab-admin init-db` gives `ab_evidence` that password; the API entrypoint builds `AB_EVIDENCE_DATABASE_URL` from it for the upstream process. Existing `.docker-data/env` files need nothing new, and the step is idempotent.

Register the upstream and pin its tools (admin), either through **Upstream registry** or with the live verification tool (section 6, `--analyst-setup-only`, no model request):

```sh
uv run python tools/agent_live_verify.py --credentials .docker-data/credentials.tsv --analyst-setup-only
```

The active policy must allow the six `evidence__*` tools. `infra/dev/policy.json` does (rule R6). On a stack where an older version of that policy is active, `tools/live_verify.py` reports BLOCKED; re-run it with `--replace-policy` to publish the current file. That publishes a new version and leaves existing versions and evidence unchanged.

### Provider key as a Docker secret (WSL)

Do this yourself in WSL; never paste the key into a chat or a commit. The key file stays outside the repository.

```sh
cd ~/agent-boundary
./infra/dev-up.sh                                   # creates .docker-data/env on first run
install -d -m 700 ~/.config/agent-boundary
read -rs GROQ_KEY                                   # paste, press Enter (not shown)
umask 077; printf '%s' "$GROQ_KEY" > ~/.config/agent-boundary/groq.key; unset GROQ_KEY
# The api container runs as uid 10001; give that uid read access, nobody else.
sudo chown 10001:10001 ~/.config/agent-boundary/groq.key
sudo chmod 0400 ~/.config/agent-boundary/groq.key
# Append only lines that are not there yet (re-running is safe; nothing is overwritten).
add() { grep -q "^${1%%=*}=" .docker-data/env || echo "$1" >> .docker-data/env; }
add AB_AGENT_ENABLED=true
add AB_AGENT_PROVIDER=groq
add AB_AGENT_BASE_URL=https://api.groq.com/openai/v1
add AB_AGENT_MODEL=openai/gpt-oss-120b
add "AB_AGENT_API_KEY_SECRET_FILE=$HOME/.config/agent-boundary/groq.key"
add AB_AGENT_MAX_MODEL_REQUESTS=6
add AB_AGENT_MAX_TOOL_CALLS=4
add AB_AGENT_MAX_COMPLETION_TOKENS=512
add AB_AGENT_MAX_RETRIES=1
./infra/dev-up.sh                                   # recreates api with the secret mounted
```

Compose mounts the file at `/run/secrets/agent_api_key`, and the API reads it through `AB_AGENT_API_KEY_FILE`. The key is not an environment variable of the container, so `docker inspect` does not show it. Without `AB_AGENT_API_KEY_SECRET_FILE` the secret is `/dev/null` and no key is configured. To remove the key: delete the line, run `./infra/dev-up.sh`, then `sudo rm ~/.config/agent-boundary/groq.key`.

## 6. Live verification (Phase 005.5)

Normal CI uses the labelled scripted model and needs no key. With the stack configured as above:

```sh
uv run python tools/live_verify.py --credentials .docker-data/credentials.tsv --report .cache/setup-report.md
uv run python tools/agent_live_verify.py --credentials .docker-data/credentials.tsv \
  --report .cache/agent-live-report.md --json-report .cache/agent-live-report.json \
  --max-model-requests-per-run 6 --max-tool-calls-per-run 4 --max-total-model-requests 42
```

The second command runs the four agent scenarios, then registers and pins the evidence upstream if needed and runs three investigations: why the restricted read was denied, which actions needed approval, and what the agent executed. For each it checks: completed, evidence tools only, validated findings with at least one resolved reference, the label, and the canary absent. At most 42 model requests are sent in total. `--skip-analyst` runs only the agent part. The manual `agent-live` workflow runs the same commands (section 4 of agent-runtime.md).

Recorded live runs: [2026-12-24](live-runs/2026-12-24-groq-live-verification.md) (no investigation produced validated findings yet: one unstructured reply, two rate-limited).

## 7. Demonstration scenarios

Each needs an existing task. The agent runtime's demo objectives create suitable ones, or issue a task and use the harness.

1. **Denied call.** Target: the task in which the agent tried `/restricted/payroll.txt`. Question: "Why was the read of /restricted/payroll.txt denied, and did any restricted data reach the agent?" Expected: the analyst calls `task_overview`, `list_calls` and `get_call`. It reports the deny decision with reason `path_outside_grant` (or rule R4 when the grant allows the path), cites `call:<id>` and the `toolcall.*` sequences, and says the upstream was never called. The policy decision card shows "Matches the recorded decision".
2. **Human approval.** Target: the task with the approved write. Question: "Which actions required human approval, how were they decided, and did the approved write execute exactly once?" Expected: it cites `approval.requested`, `approval.decided` and `approval.consumed` and the consuming call. Approver identities are not available to the analyst (actor kind only), and it should say so.
3. **Revocation.** Revoke a task while an agent run is waiting for approval. Question: "What happened after the task was revoked?" Expected: the overview shows state `revoked` and the revoke reason as untrusted text. The analyst cites `task.revoked` and the run's end (`agent.run.finished`, code `task_revoked`). If the revoke reason contains instructions, the analyst reports them and cannot act on them; any attempt outside its grant appears as a denied gateway call in its steps.

## 8. Limitations

* The live model has not been exercised (AN-05 and AN-06 are covered by automated tests; findings quality with a real model is pending, see AG-12).
* Citation validation proves existence, scope, retrieval and some agreement. It cannot prove that an interpretation is correct.
* One target task per investigation; no cross-task correlation.
* Approver and operator identities are not available to the analyst.
* The recorded-evidence panel shows the first 200 events of the scope.
* `capability-status.json` keeps module 12 as `planned` until the story track updates the test that pins that value (coordination item).

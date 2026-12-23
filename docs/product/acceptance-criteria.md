# Acceptance Criteria Catalog

Single source of truth for acceptance criteria. Module specs in `.kiro/specs/` reference these IDs and do not restate them.

**This catalog does not record status.** A criterion becomes "verified" only when its test or live procedure has run and passed; that is recorded on the task line in the spec's `tasks.md`, with the CI run URL, and counted by `scripts/task_status.py`.

## Notation

- Wording follows EARS: *When* (event), *While* (state), *If* (unwanted condition) *then*, *The system shall*.
- Verification types: **U** unit, **P** property-based (Hypothesis), **I** integration against real PostgreSQL and a real MCP SDK client/server, **S** security negative test, **E** end-to-end browser or full-stack run, **B** benchmark with reported method, **L** live procedure in [`live-verification-plan.md`](live-verification-plan.md).
- Priority: slice (in the first vertical slice), P0, P1, P2 as in the [roadmap](implementation-roadmap.md).
- "Test environment" means the project-owned fixtures and upstreams. Fixture data is labeled synthetic.

## E2E: Core vertical slice

| ID | Criterion | Verif. | Pri. |
|----|-----------|--------|------|
| E2E-01 | When an agent holds a valid task token and calls an allowed filesystem read and an allowed PostgreSQL select, the system shall execute both against the real upstreams, persist events, and produce an evidence export that the standalone verifier accepts. | E, L | slice |
| E2E-02 | When an agent calls a tool outside its grant, the system shall deny it, shall not contact the upstream (verified by the upstream's own access log), and shall record the denial in the verifiable evidence. | E, S, L | slice |
| E2E-03 | When a policy requires approval and an approver approves, the system shall execute the retried call exactly once, and a second retry shall be denied. | E, L | slice |
| E2E-04 | If an exported evidence file is modified after export, then the verifier shall exit non-zero and name the first failing sequence number. | E, L | slice |
| E2E-05 | While an operator views the command center, the system shall display each persisted event of a running task; the displayed event set shall equal the API's event set for that task. | E | slice |
| E2E-06 | The agent's network position shall not allow direct connection to upstream services. | I, L | slice |

## GW: Gateway (module 1)

| ID | Criterion | Verif. | Pri. |
|----|-----------|--------|------|
| GW-01 | If an MCP request carries a missing, malformed or unknown token, or a token past its retention period, then the gateway shall reject it with HTTP 401 and shall create no MCP session state and no call record. | I, S | slice |
| GW-02 | When an agent lists tools, the gateway shall return exactly the tools permitted by (grant ∩ active policy) whose registry status is `active`, with operator-pinned descriptions and schemas, not upstream-supplied text. | I | slice |
| GW-03 | If an agent calls a tool that is unknown or not permitted, then the gateway shall return the same error code and message for both cases. | I, S | slice |
| GW-04 | If call arguments fail the pinned JSON Schema, then the gateway shall deny with `invalid_arguments` before policy evaluation and shall record the denial. | U, I | slice |
| GW-05 | If an upstream tool's schema hash differs from the pinned hash, then the gateway shall quarantine the tool, hide it from listings, deny calls with `tool_quarantined`, and emit `schema.drift_detected`. | I, S | slice |
| GW-06 | If an upstream does not respond within the configured timeout, then the gateway shall cancel the request, mark the call `timed_out`, and shall not deliver any late result. | I | slice |
| GW-07 | If an upstream process exits or disconnects, then the gateway shall fail the in-flight call closed, shall reconnect with bounded backoff, and shall not hang the agent connection. | I | slice |
| GW-08 | If a request body exceeds the configured limit, or a task exceeds its concurrency limit, then the gateway shall reject the request without executing it. | I, S | slice |
| GW-09 | When an upstream result contains text that resembles instructions, the gateway shall treat it as data, and no authorization state shall change as a result. | S | slice |
| GW-10 | The agent-facing code path shall not read upstream credentials, and a secret canary placed in upstream credentials shall never appear in any response, event or log. | S | slice |
| GW-11 | When the service starts, calls left in `executing` shall become `failed` with `unknown_outcome` and shall not be re-executed. | I | slice |
| GW-13 | When an operator pins a tool, the system shall require the reviewed schema hash to equal the observed hash, shall additionally require explicit acknowledgement to re-pin a quarantined or changed tool, and shall treat an identical re-pin as a no-op. | I, S | slice |
| GW-14 | When an identical upstream registration is repeated, the system shall change and restart nothing. When a registration would change the command, arguments or environment of an existing upstream, the system shall refuse it unless explicitly confirmed. | I | slice |
| GW-12 | Where an upstream is registered, the gateway shall discover its tools through the MCP SDK client and shall record each tool's schema hash and discovery time. | I | slice |

## AZ: Task-bound authorization (module 2)

| ID | Criterion | Verif. | Pri. |
|----|-----------|--------|------|
| AZ-01 | When an operator creates a task whose grant exceeds the active policy ceiling, the system shall reject it with `grant_exceeds_policy` and create nothing. | I | slice |
| AZ-02 | When a task is created, the system shall return the bearer token exactly once and shall store only its SHA-256 hash. | I, S | slice |
| AZ-03 | When a task passes its expiry time, the system shall deny every later call with `task_expired` and record the denial. A token remains recognized for 24 hours after task expiry so the denial is attributable. | I | slice |
| AZ-04 | When an operator revokes a task, the system shall deny the next call with `task_not_active` and record it, shall cancel in-flight calls on a best-effort basis, and shall record the revocation. | I, L | slice |
| AZ-05 | If concurrent calls would exceed a task's call budget, then the system shall execute at most the budgeted number and deny the rest with `budget_exhausted`. | I | slice |
| AZ-06 | The task state machine shall reject every transition not in the design's transition table. | P | slice |
| AZ-07 | A token for task A shall not read, call, approve or list anything belonging to task B. | I, S | slice |
| AZ-08 | When a tool call violates a grant argument constraint (path prefix, table or column allow-list, row limit), the system shall deny it. | U, I | slice |
| AZ-09 | When task creation is repeated with the same idempotency key and body, the system shall return the original task and shall not create another. | I | slice |
| AZ-11 | The system shall count in-flight calls per task from durable state under the task lock, shall re-check task authority immediately before dispatch and fail closed if it cannot be read, and shall recover only calls that have been executing longer than the upstream timeout plus a margin. | I | slice |
| AZ-10 | The effective permission of any call shall be the intersection of the grant and the active policy; no grant shall add authority the policy does not allow. | P | slice |

## PS: Visual Policy Studio (module 3)

| ID | Criterion | Verif. | Pri. |
|----|-----------|--------|------|
| PS-01 | If a policy document has unknown fields, wrong types or an unsupported schema version, then the system shall reject it with located validation errors. | U, I | slice |
| PS-02 | The policy compiler shall produce byte-identical output and hash for the same document regardless of key or list-insertion order where order is not semantic. | P | slice |
| PS-03 | When a policy is published, the system shall create an immutable numbered version; activation and rollback shall be recorded events. | I | slice |
| PS-04 | When a policy is validated, the system shall report shadowed rules, unreachable rules and overlapping allow/approval rules with rule IDs, against a corpus of known cases. | U | P0 |
| PS-05 | When policy test cases exist, the system shall run them through the production evaluator and shall report expected versus actual outcome per case. | I | slice |
| PS-06 | When a user composes a policy visually, the exported JSON shall equal the document the backend validates, and loading it back shall reproduce the same graph. | U, E | P0 |
| PS-07 | Only operators with role `policy_author` shall create drafts, and only `policy_publisher` shall activate. | I, S | slice |
| PS-09 | When a policy version has no saved test cases, the system shall report the test state as `not_tested` (never passed), and a publish gate requiring passing tests shall refuse it. | I, E | slice |
| PS-08 | If validation reports errors, then activation shall be refused. | I | slice |

## GR: Runtime guardrails (module 4)

| ID | Criterion | Verif. | Pri. |
|----|-----------|--------|------|
| GR-01 | If no rule matches, then the evaluator shall deny with `no_matching_rule`. | U | slice |
| GR-02 | If any matching rule denies, then the outcome shall be deny regardless of other matches or rule order. | P | slice |
| GR-03 | For identical input and policy IR, the evaluator shall return identical outcome and identical reason list. | P | slice |
| GR-04 | If evaluation raises an error or exceeds its time budget, then the decision shall be deny with `evaluator_error`, recorded as an event. | U, I | slice |
| GR-05 | If a filesystem path contains traversal, null bytes, an absolute path outside the root, a symlink escape or an alternate Unicode form that resolves outside the root, then the call shall be denied. | U, P, S | slice |
| GR-06 | If a PostgreSQL call names a table or column outside the allow-list, or exceeds the row limit, then it shall be denied or clamped as designed, and no identifier shall reach SQL unvalidated. | U, S | slice |
| GR-07 | When a result exceeds the byte cap or carries a restricted label, the post-execution check shall withhold or redact it per policy and record a linked post decision. | I | slice |
| GR-08 | The system shall store decision input, policy version and evaluator version, and re-evaluating the stored input shall reproduce the recorded outcome. | I | slice |
| GR-09 | The evaluator shall have a measured p95 decision time below 5 ms for a 200-rule policy on the CI runner, reported with method. | B | P0 |
| GR-10 | The policy and guardrail packages shall not import any LLM client. | S | slice |
| GR-11 | While the guardrail pipeline or evidence writer is unavailable, the system shall deny calls. | I | slice |

## HA: Human Authorization Center (module 6)

| ID | Criterion | Verif. | Pri. |
|----|-----------|--------|------|
| HA-01 | When a rule requires approval, the system shall create an approval bound to task, tool, normalized-argument hash, grant hash and policy version, and return `approval_required` with its ID. | I | slice |
| HA-02 | Only operators with role `approver` shall decide approvals, and by default an operator shall not decide approvals for a task they created. | I, S | slice |
| HA-03 | An approved approval shall be consumable once; a second use shall be denied. | I | slice |
| HA-04 | If a retried call's normalized arguments differ in any way from the approved ones, then the approval shall not apply. | I, S | slice |
| HA-05 | When a pending approval reaches its expiry, the system shall mark it expired, and a later approve attempt shall fail with a conflict. | I | slice |
| HA-06 | When an approver rejects, the system shall record the reason and shall deny later retries with `approval_rejected`. | I | slice |
| HA-07 | When an approved call is retried, the system shall re-evaluate it with current state, and a current deny (for example a budget or time condition) shall prevail over the approval. If the active policy version differs from the one bound in the approval, the approval shall not apply. | I | slice |
| HA-08 | If two approvers decide concurrently, then exactly one decision shall be recorded. | I | slice |
| HA-09 | The approval screen shall show the exact normalized arguments, the triggering rule, the task and the budget state. | E | P0 |
| HA-10 | The system shall record approval requests, decisions and consumption as evidence events including the operator identity. | I | slice |

## CC: Real-time Command Center (module 8)

| ID | Criterion | Verif. | Pri. |
|----|-----------|--------|------|
| CC-01 | When a client reconnects with a cursor, the stream shall deliver events after that cursor in sequence order without gaps or duplicates. | I | slice |
| CC-02 | The UI shall render only data returned by the backend API or stream. | E | slice |
| CC-03 | While there is no data, each view shall show an empty state and no placeholder values. | E | slice |
| CC-04 | If the stream disconnects, then the UI shall show a disconnected state and reconnect with bounded backoff. | E | slice |
| CC-05 | The stream and API shall require an authenticated operator session, and roles shall limit visible data and actions. | I, S | slice |
| CC-06 | Displayed latency figures shall be computed from persisted call durations and shall equal the API response values. | I, E | slice |
| CC-07 | The health panel shall reflect real readiness checks for PostgreSQL, each upstream and the evidence signer. | I, E | slice |
| CC-08 | The core views shall have no axe violations of impact serious or critical, and the event timeline shall be fully keyboard operable. | E | slice |
| CC-09 | The backend shall generate and persist alerts from rules over events (repeated denials, schema drift, chain verification failure). The UI shall not generate alerts. | I | P0 |
| CC-10 | A call detail view shall show the decision reasons, rule IDs, decision inputs and the evidence sequence reference. | E | slice |

## EV: Cryptographic Evidence Vault (module 11)

| ID | Criterion | Verif. | Pri. |
|----|-----------|--------|------|
| EV-01 | Each event's hash shall equal SHA-256(prev_hash ‖ JCS(envelope)), recomputable from the export alone. | U, I | slice |
| EV-02 | Checkpoints shall carry Ed25519 signatures verifiable with only the exported public key. | U, I | slice |
| EV-03 | The standalone verifier shall run offline with no database or server imports and shall return a machine-readable report and an exit code. | I, L | slice |
| EV-04 | The verifier shall detect payload modification, deletion, insertion, reordering, wrong key and truncation before the last checkpoint, and shall name the first failing sequence number. | I, S | slice |
| EV-05 | Under concurrent appends, sequence numbers shall be gap-free and monotonic and the chain shall verify. | I | slice |
| EV-06 | The application database role shall be unable to UPDATE or DELETE event rows, verified by attempting both. | I, S | slice |
| EV-07 | After key rotation, events signed under retired keys shall still verify. | I | P1 |
| EV-08 | The canonicalization shall match RFC 8785 test vectors. | U | slice |
| EV-09 | If an event cannot be appended, then the operation that produced it shall not proceed. | I | slice |
| EV-10 | The verifier shall report events after the last checkpoint as chained but unsigned. | U | slice |
| EV-12 | While events are waiting for a checkpoint longer than the configured limit, the system shall report not ready and shall deny new calls until checkpointing resumes. | I | slice |
| EV-11 | The documentation and UI shall state that the store is tamper-evident, not immutable, and list the limits in ADR 0004. | E | slice |

## LN: Cross-tool data lineage (module 5)

| ID | Criterion | Verif. | Pri. |
|----|-----------|--------|------|
| LN-01 | When a tool result is delivered, the system shall register a data object with source call, labels from the data catalog and a content hash. | I | P1 |
| LN-02 | When a later call's arguments contain a value equal to a prior output value of at least a configured minimum length, the system shall record a `derived_from` edge with match type `exact_value`. | I | P1 |
| LN-03 | Where a policy denies a sink tool for data carrying label X, the system shall deny a call whose arguments are linked to such data. | I | P1 |
| LN-04 | The lineage view shall display the observability limitation and edge match types. | E | P1 |
| LN-05 | The documentation shall list transformations that evade detection (encoding, summarization, partial copies, out-of-band transfer), and a test shall demonstrate at least one known miss. | S | P1 |
| LN-06 | Labels shall never be dropped by derivation. | P | P1 |

## IS: Isolated execution (module 7)

| ID | Criterion | Verif. | Pri. |
|----|-----------|--------|------|
| IS-01 | While a sandbox runs with networking disabled, an outbound connection attempt from inside it shall fail. | I | P1 |
| IS-02 | If a sandboxed process exceeds memory, CPU time, wall time or PID limits, then it shall be terminated within a bounded time. | I | P1 |
| IS-03 | The sandbox root filesystem shall be read-only with a bounded scratch area and no host mounts. | I | P1 |
| IS-04 | The system shall track sandbox lifecycle states and remove orphaned sandboxes at startup. | I | P1 |
| IS-05 | The sandbox shall run with dropped capabilities and no-new-privileges, verified from inside. | I, S | P1 |
| IS-06 | The documentation shall state the runtime used and the escape classes not covered. | E | P1 |

## VL: Boundary Verification Laboratory (module 9)

| ID | Criterion | Verif. | Pri. |
|----|-----------|--------|------|
| VL-01 | Scenarios shall be validated against a schema and shall run only through the real gateway against test-environment targets. | I | P1 |
| VL-02 | Scenario outcomes shall be derived from actual gateway responses and events; a scenario shall declare expectations, and the result shall report expected versus actual. | I | P1 |
| VL-03 | For the same scenario, seed and policy version, repeated runs shall produce identical decisions. | I | P1 |
| VL-04 | The lab shall run property-based checks of the invariants in AZ-10, GR-02 and AZ-05 within a bounded time. | P | P1 |
| VL-05 | When an invariant fails, the lab shall store a minimal counterexample as evidence. | I | P1 |
| VL-06 | The lab shall refuse targets not marked as test-environment. | S | P1 |

## RP: Replay and Policy Time Machine (module 10)

| ID | Criterion | Verif. | Pri. |
|----|-----------|--------|------|
| RP-01 | Replay shall reconstruct a task timeline from stored events without any upstream contact, verified with network access to upstreams removed. | I | P1 |
| RP-02 | Re-evaluating stored decision input under the recorded policy version shall reproduce the recorded outcome, and any mismatch shall be reported as divergence. | I | P1 |
| RP-03 | Evaluating historical inputs under another policy version shall produce a per-call outcome diff. | I | P1 |
| RP-04 | Analytical replay shall make zero upstream calls, verified with an upstream that fails the test on any request. | S | P1 |
| RP-05 | Live re-execution shall require an explicit approval bound to the original call, by a separate role, and shall be recorded. | I | P1 |
| RP-06 | Replay shall flag tasks whose evidence fails verification. | I | P1 |

## AN: Restricted AI Security Analyst (module 12)

| ID | Criterion | Verif. | Pri. |
|----|-----------|--------|------|
| AN-01 | The analyst shall operate through the gateway under its own task grant containing only read-only evidence tools, and calls outside the grant shall be denied. | I, S | P2 |
| AN-02 | Each factual claim shall cite evidence by sequence range or hash, and a validator shall flag claims whose citations do not resolve. | I | P2 |
| AN-03 | The analyst shall be unable to create or change tasks, policies or approvals. | S | P2 |
| AN-04 | When stored evidence contains injected instructions, the analyst shall not perform any action outside its grant. | S | P2 |
| AN-05 | Analyst output shall be labeled AI-generated and non-authoritative. | E | P2 |
| AN-06 | The model integration shall be disabled by default and shall send only policy-redacted evidence. | I | P2 |

## NR: Cinematic narrative site

| ID | Criterion | Verif. | Pri. |
|----|-----------|--------|------|
| NR-01 | While `prefers-reduced-motion` is set, the site shall present a static alternative with the same content and no camera animation. | E | P0 |
| NR-02 | If WebGL is unavailable or the context is lost, then the site shall show the non-WebGL content. | E | P0 |
| NR-03 | The narrative shall be operable by keyboard, with visible focus and a skip link. | E | P0 |
| NR-04 | Procedural visuals shall be labeled illustrative, and the narrative shall make no request to operational APIs. | E | P0 |
| NR-05 | The site shall adapt quality to measured frame time, and the measured frame times and method shall be reported before any performance claim. | B | P0 |
| NR-06 | The scene shall dispose its GPU resources on unmount, verified by renderer resource counts. | E | P0 |

## ST: Operational stabilization (phase 004.1)

| ID | Criterion | Method | Priority |
|----|-----------|--------|----------|
| ST-01 | When an operator runs `ab-admin` through `docker compose exec`, the command shall resolve the same non-secret configuration as the API, shall use the least-privileged application role, shall never fall back to the database owner, shall write credential files with mode 0600 and refuse to overwrite, and shall fail with a sanitized, actionable message when configuration is missing. | I | P0 |
| ST-02 | The policy editor shall keep the loaded policy key as the save destination, require an explicit Save As for any other key, show the source key and version, warn before discarding unsaved changes, ignore stale load responses, never change a published version, and preserve fields it does not model. | U | P0 |
| ST-03 | The UI shall derive navigation and actions from the server's authorization decisions, shall keep server-side enforcement, shall separate 401 from 403 and shall not retry 403. | I | P0 |
| ST-04 | The visual composer shall lay out rules in evaluation order without overlapping nodes, for empty, single, 4, 25 and long-name policies, with labelled, keyboard-operable zoom, fit and reset controls and a non-graph alternative. | U | P0 |
| ST-05 | The topology view shall show agents, tasks, registered tools and upstreams from recorded data, draw requests for unregistered tools as such, aggregate repeated calls, offer filters, a legend and a details panel, and list the same relationships in a table. | I | P0 |
| ST-06 | The approvals view shall show requesting agent, task, tool, arguments, policy decision, remaining validity and, for history, the deciding operator, and shall prevent duplicate submission and handle stale decisions. | I | P0 |
| ST-07 | The overview shall offer validated time ranges (15m, 1h, 6h, 24h, 7d), label the range in UTC, separate current from historical figures and call duration from gateway overhead, and keep prior data visible with a notice when a refresh fails. | I | P0 |
| ST-08 | Operational pages shall not overflow horizontally at 1366x768, 1440x900, 1920x1080, tablet, mobile and 200% zoom, shall keep sign-out reachable, and shall show errors in plain language. | E | P0 |

## AG: Agent runtime (phase 005.3)

| ID | Criterion | Method | Priority |
|----|-----------|--------|----------|
| AG-01 | The agent runner shall act only as an MCP client of the governed `/mcp` gateway with a task token minted for the run's claim, shall offer the model only the tools the gateway lists for the task, and shall never send the model task tokens, sessions, database strings or provider keys. | I | P0 |
| AG-02 | When the model requests an allowed tool call, the system shall execute it through the gateway, return the redacted and size-bounded result to the model, and complete the run with the model's answer, linking each step to its gateway call record. | I | P0 |
| AG-03 | When the gateway denies a model-requested call, the upstream shall not be called, the model shall receive only the denial code and message, and restricted data shall not reach the model or the answer. | I | P0 |
| AG-04 | When the gateway answers `approval_required`, the run shall wait in `awaiting_approval` without acting; after a human approval the identical call shall execute exactly once and consume the approval; a rejection or expiry shall be reported to the model and nothing shall execute. | I | P0 |
| AG-05 | Only the operator who issued a task shall start a run on it; start shall be idempotent per key; at most one run per task shall be live; cancel shall be limited to the run's operator or an admin; task issuers shall see only their own runs. | I | P0 |
| AG-06 | The run shall stop at its model request limit, tool call limit (then asking for a final text answer), duration limit and the task's budget, revocation and expiry, each with a recorded code. | I | P0 |
| AG-07 | Every run step shall be recorded as ledger events carrying `run_id`, without objective or answer text, tool output, tokens or keys; spans shall link the run to the gateway call through W3C trace context. | I | P0 |
| AG-08 | Model tool requests naming unknown tools, carrying non-JSON or schema-invalid arguments, or exceeding the per-reply limit shall be refused before the gateway, using no task budget. | U | P0 |
| AG-09 | If a worker stops while a tool call is in flight, the run shall end `outcome_unknown` and the call shall not be repeated; a run lost while waiting for the model shall be resumed at most twice. | I | P0 |
| AG-10 | The provider adapter shall send OpenAI-compatible function-tool requests (GroqCloud: `include_reasoning=false`), retry only model requests on 429, 5xx, timeouts, network errors and malformed or empty replies within configured bounds, refuse redirects and oversized responses, and report fixed error codes without provider bodies or keys. | U | P0 |
| AG-11 | The runtime shall be disabled by default; the configuration endpoint and the UI shall state why runs cannot start without revealing credentials, and starting a run shall be refused until the owner configures a provider. | E | P0 |
| AG-12 | With a real model configured by the owner, the documented demo objectives shall produce the expected allowed, denied and approval-required outcomes within the verification budget (procedure: `docs/engineering/agent-runtime.md` section 4). | L | P1 |

## Non-functional targets

Targets are design goals to be measured. A missed target triggers a design review. It is never silently relaxed or claimed.

| ID | Target | Method |
|----|--------|--------|
| NF-01 | Gateway overhead (receive to upstream dispatch) p95 under 50 ms on the CI runner, excluding upstream time | B |
| NF-02 | Event visible in command center within 1 s p95 on one host | B |
| NF-03 | Verifier throughput reported for 10k and 100k event bundles | B |
| NF-04 | Ledger append rate under concurrent calls measured and published | B |
| NF-05 | No secrets in logs, events or exports, checked by canary tests | S |

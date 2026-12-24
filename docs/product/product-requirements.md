# Product Requirements

Status: **specification, nothing implemented.** Criteria IDs refer to [`acceptance-criteria.md`](acceptance-criteria.md). Slice-level designs for modules 1, 2, 3, 4, 6, 8 and the minimal part of 11 live in `.kiro/specs/`.

## 1. Problem

Autonomous agents call tools that read data, change systems and move information between them. Today, limits on what an agent may do are usually set in a prompt, in a tool's own coarse API key, or in static roles that were written for humans with stable job functions. These controls fail in specific, well-understood ways:

- A prompt instruction is advice to a model. Prompt injection in a document, web page or tool result can override it.
- A static role grants the same authority for every task the agent performs, so authority is far wider than any single task needs and stays valid after the task ends.
- A tool credential held by the agent can be used outside the intended workflow.
- After an incident, logs are mutable and incomplete, so a team cannot show a third party what the agent was permitted to do and what it did.

Agent Boundary proposes to put a deterministic enforcement point between agents and their tools, grant authority per task, and produce evidence that can be verified without trusting the live system.

## 2. Goal and scope

Goal: a working execution control plane whose enforcement decisions are computed by deterministic code, and whose claims are backed by tests and a published list of limits.

In scope: twelve capability modules (section 5), a cinematic product narrative site, and an operational application.

Out of scope for this phase of the project, unless later approved: multi-tenant SaaS operation, paid external services, production deployment, SOC 2 or similar attestations, protection against a compromised host kernel or compromised database superuser plus signing key.

## 3. Users

| Role | Needs |
|------|-------|
| Platform / security engineer | Register upstream tools, write and publish policy, see what agents do |
| Task owner | Issue a time-limited, narrow grant for a specific agent task |
| Approver | Decide on held actions with full context |
| Auditor | Verify that evidence is intact without trusting the operator |
| Security analyst | Investigate incidents, replay decisions, test policy changes |

Named personas, customers and adoption numbers are intentionally not invented here. Roles map to RBAC roles in the spec: `admin`, `policy_author`, `policy_publisher`, `task_issuer`, `approver`, `auditor`.

## 4. Global requirements

| ID | Requirement |
|----|-------------|
| G-01 | The system shall deny by default and fail closed on any enforcement-path error. |
| G-02 | Allow/deny/approval decisions shall be computed by deterministic code; no model output shall decide them. |
| G-03 | Every state change that affects authority or execution shall commit atomically with its evidence event. |
| G-04 | All input at trust boundaries shall be validated by strict schemas with size limits. |
| G-05 | Every outbound call shall have a timeout, bounded retries where retry is safe, and cancellation. |
| G-06 | Operational screens shall show only real backend state. Illustrative visuals shall be labeled as such. |
| G-07 | Documentation and UI shall not claim a security property without a passing test and a stated assumption. |
| G-08 | Test fixtures shall be labeled synthetic and shall never be presented as customer data. |

## 5. Capability modules

Each module lists: problem; users and workflows; requirements; non-functional; frontend; backend; persistence; contracts; algorithms and state machines; security boundaries; failure modes; dependencies; observability; acceptance; live verification; limitations; definition of done. All modules share the generic definition of done in [`definition-of-done.md`](../../.kiro/steering/definition-of-done.md). "DoD+" lists module-specific additions. Live procedure IDs (V-xx) are in [`live-verification-plan.md`](live-verification-plan.md).

---

### 01 Universal AI Agent and MCP Gateway (slice, P0)

- **Problem.** Agents connect to many tool servers directly, each with its own credentials and no common point of control, so nobody can enforce or record what an agent does.
- **Users and workflows.** Platform engineer registers an upstream and pins its tools. Agent connects with a task token, lists permitted tools, calls them. Detail: [user-workflows.md](user-workflows.md) W1, W3.
- **Requirements (EARS).**
  - When an agent connects over MCP Streamable HTTP with a valid task token, the gateway shall authenticate it per request. (GW-01)
  - When an agent lists tools, the gateway shall return only permitted, pinned tools. (GW-02)
  - When an agent calls a tool, the gateway shall validate, authorize, execute through the upstream MCP client and return a guarded result. (GW-04, GW-06, E2E-01)
  - If an upstream tool changes its schema, then the gateway shall quarantine it. (GW-05)
- **Non-functional.** NF-01. Request body limit, per-task concurrency limit, per-call timeout, all configurable with safe defaults.
- **Frontend.** Upstream registry view with tool list, schema hash, quarantine status and the diff on drift; connection instructions for agents.
- **Backend.** Official MCP SDK low-level server (agent side) and client sessions (upstream side). Tool registry with pinned schemas. Call pipeline described in the `gateway` spec.
- **Persistence.** `upstreams`, `tool_registry`, `tool_calls`, `decisions`, `events`.
- **Contracts.** MCP over Streamable HTTP, `Authorization: Bearer`. Operator REST API for upstream registration. OpenAPI generated from code.
- **Algorithms and state machines.** Tool call machine: `received -> denied | pending_approval | executing`; `executing -> succeeded | failed | timed_out | cancelled`; then post-check to `delivered | withheld`. Full table in spec.
- **Security boundaries.** Agent untrusted; upstream responses untrusted data; only the gateway process holds upstream credentials; pinned descriptions defeat tool-description injection from upstream.
- **Failure modes.** Upstream timeout, crash, schema drift, malformed result, oversized result, token invalid, DB unavailable (deny), evidence write fails (deny). Handled per GW-01..GW-11.
- **Dependencies.** Modules 2, 4, 11 (minimal). PostgreSQL. Upstream servers.
- **Observability.** Metrics `ab_gateway_requests_total{outcome}`, `ab_gateway_overhead_seconds`, `ab_upstream_errors_total{upstream}`; OpenTelemetry span per call; events `toolcall.*`.
- **Acceptance.** GW-01..GW-12, E2E-01, E2E-02, E2E-06.
- **Live verification.** V-01, V-02, V-06.
- **Limitations.** Controls only traffic that goes through the gateway. An agent with other network paths to tools can bypass it unless the deployment removes them; the product can verify only its own network position (E2E-06). The slice speaks Streamable HTTP and stdio-upstream only. TLS termination is a deployment concern and is not provided in the slice.
- **DoD+.** Interception works with a real MCP client from the SDK; no mock of the gateway in e2e tests.

### 02 Task-Bound Authorization Engine (slice, P0)

- **Problem.** Agent authority is usually standing and broad. Authority should exist for one task, for a bounded time, with a bounded budget.
- **Users and workflows.** Task owner creates a task with a grant; agent uses token; owner revokes. W2.
- **Requirements.**
  - When a task is created, the engine shall issue an immutable grant, bounded by the policy ceiling. (AZ-01, AZ-10)
  - While a task is active, the engine shall enforce expiry, budget and argument constraints on every call. (AZ-03, AZ-05, AZ-08)
  - When a task is revoked, the engine shall deny subsequent calls. (AZ-04)
- **Non-functional.** Task lookup adds under 5 ms p95 locally (measured).
- **Frontend.** Task creation form with constraint builders, task list, revoke action with confirmation, token shown once.
- **Backend.** Grant model, token issuance (256-bit random, SHA-256 at rest), atomic budget reservation.
- **Persistence.** `agents`, `tasks`, `grants`, `task_tokens`, `idempotency_keys`.
- **Contracts.** `POST /v1/tasks` (Idempotency-Key required), `POST /v1/tasks/{id}/revoke`, `GET /v1/tasks`.
- **State machine.** `active -> completed | expired | revoked | exhausted`. Terminal states are final. (AZ-06)
- **Security boundaries.** Token theft within TTL is possible; mitigated by short TTL, revocation and hashing at rest. Tokens are not logged.
- **Failure modes.** Race on budget (AZ-05), clock skew (time injected, DB time authoritative), duplicate create (AZ-09).
- **Dependencies.** Policy (ceiling), PostgreSQL.
- **Observability.** `ab_tasks{state}`, events `task.*`.
- **Acceptance.** AZ-01..AZ-10.
- **Live verification.** V-03, V-04.
- **Limitations.** Delegation chains (agent spawning sub-agents with narrower grants) are not in the slice. Authority is per task token, not per human end user.
- **DoD+.** Concurrency test for budget runs against real PostgreSQL.

### 03 Visual Policy Studio (slice API, P0 UI)

- **Problem.** Policy written as text by one expert is hard to review, test and explain to approvers.
- **Users and workflows.** Policy author composes, validates, tests, publishes; publisher activates. W4.
- **Requirements.**
  - When a policy is saved, the system shall validate it against the typed schema. (PS-01)
  - When a policy is compiled, the output shall be deterministic. (PS-02)
  - When a policy is published, the system shall create an immutable version. (PS-03)
  - When validation runs, the system shall report conflicts. (PS-04)
  - When test cases are run, the system shall use the production evaluator. (PS-05)
- **Non-functional.** Validation of a 200-rule policy returns within 500 ms locally (measured).
- **Frontend.** Slice: Monaco JSON editor with schema-driven validation and test runner. P0 follow-up: node-graph composer (React Flow, ELK layout) that edits the same document. Version history and diff.
- **Backend.** Pydantic policy models, compiler to IR with canonical hash, conflict analyzer, test runner.
- **Persistence.** `policy_versions`, `policy_activation`, `policy_tests`.
- **Contracts.** `POST /v1/policies` (draft), `POST /v1/policies/{id}/validate`, `POST /v1/policies/{id}/test`, `POST /v1/policies/{id}/publish`, `POST /v1/policy-activations`.
- **State machine.** `draft -> published -> active | archived`.
- **Security boundaries.** Policy documents are data; no code execution. Role separation author vs publisher.
- **Failure modes.** Invalid document, conflicts, activating a policy that would deny the system's own operation (checked by tests).
- **Dependencies.** Guardrail evaluator, evidence events.
- **Observability.** Events `policy.published`, `policy.activated`.
- **Acceptance.** PS-01..PS-08.
- **Live verification.** V-05.
- **Limitations.** The conflict analyzer is decidable only for the documented predicate subset; it reports "could not analyze" otherwise, not "no conflict".
- **DoD+.** Round-trip test between visual graph and JSON.

### 04 Runtime Guardrail Engine (slice, P0)

- **Problem.** A grant says what a task may attempt; each call still needs checking against arguments, resources and data exposure before and after execution.
- **Users and workflows.** Runs on every call; engineers inspect decisions. W3, W6.
- **Requirements.**
  - The evaluator shall implement default-deny with deny-overrides. (GR-01, GR-02)
  - The evaluator shall be deterministic and shall fail closed. (GR-03, GR-04)
  - Resource guards shall canonicalize paths and validate identifiers. (GR-05, GR-06)
  - After execution, the engine shall enforce size and label rules. (GR-07)
- **Non-functional.** GR-09.
- **Frontend.** Decision explanation panel (rule IDs, inputs, outcome) in the command center.
- **Backend.** Pure evaluator, resource guards, post-execution checks.
- **Persistence.** `decisions` with input, policy version and evaluator version.
- **Contracts.** Internal function `decide(input) -> Decision`. Decisions readable via `GET /v1/calls/{id}`.
- **State machine.** Decision phases `pre`, `post`; outcomes `allow | deny | require_approval` (pre), `deliver | redact | withhold` (post).
- **Security boundaries.** The evaluator is in the trusted computing base. Guard canonicalization is the main attack surface.
- **Failure modes.** Evaluator error, timeout, pathological policy, unknown field.
- **Dependencies.** Policy IR, task context.
- **Observability.** `ab_policy_decision_seconds`, `ab_decisions_total{phase,outcome}`.
- **Acceptance.** GR-01..GR-11.
- **Live verification.** V-02, V-07.
- **Limitations.** Label-based exposure control uses catalog labels on tables, columns and paths. It does not classify free text or detect secrets in arbitrary content.
- **DoD+.** Property tests for GR-02 and GR-03 included.

### 05 Cross-Tool Data Lineage (P1)

- **Problem.** Data read from one tool can be sent to another, and the owner cannot see or restrict that movement.
- **Users and workflows.** Security engineer investigates a flow; policy author restricts sinks for labeled data. W6.
- **Requirements.** LN-01..LN-06. Lineage covers only data that appears in tool results and arguments crossing the gateway.
- **Non-functional.** Matching adds under 20 ms p95 for tasks with up to 1,000 recorded values (measured).
- **Frontend.** Lineage graph (React Flow, ELK) of calls and data objects, edge match type, limitation banner.
- **Backend.** Data object registry; value index per task (hashed normalized values, minimum length); edge recorder; label propagation.
- **Persistence.** `data_objects`, `lineage_edges`, `value_index` (hashes only).
- **Contracts.** `GET /v1/tasks/{id}/lineage`. Decision input gains `arg_lineage` labels.
- **Algorithm.** Exact-value matching on normalized scalars and string tokens above a minimum length. Edge types: `exact_value`. Monotonic label union.
- **Security boundaries.** The value index stores hashes, never raw values, so it does not become a second copy of sensitive data. Hash matching of low-entropy values can confirm guesses; minimum length mitigates but does not eliminate this.
- **Failure modes.** Index growth (bounded per task), false positives from common values (minimum length and stop-list), matcher failure (deny when a lineage-based rule applies).
- **Dependencies.** Gateway, guardrails, events.
- **Observability.** `ab_lineage_edges_total{match_type}`.
- **Acceptance.** LN-01..LN-06.
- **Live verification.** V-08.
- **Limitations.** Cannot see data after transformation (summarization, encoding, partial copy), data typed or pasted by humans, or data moved outside the gateway. Absence of an edge is not evidence of absence of flow. The UI says so.
- **DoD+.** A test documents a known miss.

### 06 Human Authorization Center (slice, P0)

- **Problem.** Some actions should happen only with a human decision, and that decision must apply to exactly what was shown.
- **Users and workflows.** Approver reviews the pending action, approves or rejects; agent retries. W5.
- **Requirements.** HA-01..HA-10.
- **Non-functional.** Approval list refresh under 1 s via the event stream.
- **Frontend.** Approval inbox, detail page with exact arguments, rule, task, budget; approve/reject with reason; expiry countdown computed from server time.
- **Backend.** Approval service, binding hash, single-use consumption, expiry sweep (in-process scheduler plus lazy check at use).
- **Persistence.** `approvals` with unique partial index ensuring one live approval per binding.
- **Contracts.** `GET /v1/approvals`, `POST /v1/approvals/{id}/decision`. Agent sees MCP error `approval_required` with `approval_id`.
- **State machine.** `pending -> approved | rejected | expired | cancelled`; `approved -> consumed | expired`.
- **Security boundaries.** Separation of duties (HA-02). Binding prevents argument swapping. Re-evaluation at use covers policy changes (HA-07).
- **Failure modes.** Concurrent decisions (HA-08), approver account disabled mid-flight, task revoked while pending (approval cancelled).
- **Dependencies.** Gateway, authorization, policy, events.
- **Observability.** `ab_approvals{state}`, approval wait time histogram.
- **Acceptance.** HA-01..HA-10, E2E-03.
- **Live verification.** V-04.
- **Limitations.** No notification channels (email, chat) in the slice; approvers must open the application. Single approver per request. Approver identity is as strong as operator authentication.
- **DoD+.** Race test for HA-08 on real PostgreSQL.

### 07 Isolated Execution Environment (P1)

- **Problem.** Some tools run code or commands. Running them on the gateway host exposes the host.
- **Users and workflows.** Platform engineer enables a sandboxed execution tool; policy governs its use. W7.
- **Requirements.** IS-01..IS-06.
- **Non-functional.** Sandbox start time and overhead measured and reported.
- **Frontend.** Sandbox list with lifecycle state, limits, runtime, and the isolation report.
- **Backend.** Container-based runner using a local container runtime with: no network, read-only root, scratch tmpfs, CPU/memory/PID/time limits, dropped capabilities, no-new-privileges, default seccomp, non-root user. Lifecycle manager.
- **Persistence.** `sandboxes`, `sandbox_runs`.
- **Contracts.** Upstream MCP tool `sandbox__run` (schema pinned) governed by policy.
- **State machine.** `created -> running -> exited | killed | failed -> removed`.
- **Security boundaries.** The runner has access to the container runtime, which is itself privileged. That component is in the trusted computing base and must not be reachable by agents.
- **Failure modes.** Runtime unavailable (deny), limit breach (kill), orphaned containers (reaper), output flooding (cap).
- **Dependencies.** A working container runtime (blocked in the current sandbox, available in CI), gateway.
- **Observability.** `ab_sandbox_runs{result}`, events `sandbox.*`.
- **Acceptance.** IS-01..IS-06.
- **Live verification.** V-09.
- **Limitations.** Container isolation shares the host kernel. A kernel escape is out of scope. No claim is made of protection equal to a virtual machine. Stronger runtimes (gVisor, Firecracker) are future options.
- **DoD+.** Isolation tests run in CI with a real runtime, not mocked.

### 08 Real-Time Command Center (slice minimum, P0)

- **Problem.** Operators cannot govern agents they cannot see in real time.
- **Users and workflows.** Engineer watches live activity, drills into a call, handles alerts. W6.
- **Requirements.** CC-01..CC-10.
- **Non-functional.** NF-02.
- **Frontend.** Live event timeline, task list, call detail with decision explanation, topology of agents, tools and upstreams built from real records, health panel, alerts list, approvals badge. Loading, empty, error and disconnected states.
- **Backend.** SSE stream from the events table with cursor, aggregate endpoints for counts and latency, health endpoints, alert rule evaluator.
- **Persistence.** Reads `events`, `tool_calls`, `decisions`; writes `alerts`.
- **Contracts.** `GET /v1/events/stream?after=<seq>` (SSE), `GET /v1/events`, `GET /v1/metrics/summary`, `GET /v1/health/ready`.
- **Security boundaries.** Session auth, role-filtered data, CSRF on mutating routes, origin checks.
- **Failure modes.** Stream drop (cursor resume), slow client (bounded buffer then disconnect), backend down (UI disconnected state).
- **Dependencies.** Events, authorization, evidence references.
- **Observability.** The command center is itself monitored via `ab_stream_clients`, `ab_stream_lag_seconds`.
- **Acceptance.** CC-01..CC-10, E2E-05.
- **Live verification.** V-10.
- **Limitations.** Single-instance event fan-out (ADR 0005). Charts reflect persisted data only, so a quiet system shows empty charts.
- **DoD+.** E2E compares UI event set to API event set.

### 09 Boundary Verification Laboratory (P1)

- **Problem.** Policies and guardrails that were never attacked give false confidence.
- **Users and workflows.** Security engineer defines scenarios and runs invariant checks after each policy change. W8.
- **Requirements.** VL-01..VL-06.
- **Non-functional.** A lab run has a configurable time and example budget; results are reproducible by seed.
- **Frontend.** Scenario builder (typed steps), run console, results with expected versus actual, counterexample viewer, export.
- **Backend.** Scenario runner using the real MCP client against the real gateway and a dedicated test task; Hypothesis-driven invariant runner; counterexample shrinking; optional OPA differential oracle (ADR 0003 option C).
- **Persistence.** `lab_scenarios`, `lab_runs`, `lab_results` linked to evidence.
- **Contracts.** `POST /v1/lab/scenarios`, `POST /v1/lab/runs`.
- **Security boundaries.** Targets restricted to test-environment upstreams (VL-06). Lab tasks are normal tasks with a distinct label; no privileged bypass.
- **Failure modes.** Runaway generation (bounded), invariant violation (stored as evidence), target not allowed (refused).
- **Dependencies.** Gateway, authorization, guardrails, evidence.
- **Observability.** `ab_lab_runs{result}`.
- **Acceptance.** VL-01..VL-06.
- **Live verification.** V-11.
- **Limitations.** A passing run shows no counterexample was found within the budget. It does not prove absence of bugs.
- **DoD+.** No scenario may embed its own expected outcome in a way the runner returns instead of computing.

### 10 Execution Replay and Policy Time Machine (P1)

- **Problem.** After an incident or a policy change, teams ask "what would have happened under policy X" without re-triggering side effects.
- **Users and workflows.** Analyst replays a task timeline and compares policy versions. W9.
- **Requirements.** RP-01..RP-06.
- **Non-functional.** Replay of 1,000 calls completes within 10 s locally (measured).
- **Frontend.** Timeline scrubber, side-by-side decision diff, divergence highlights, policy version picker.
- **Backend.** Reconstruction from events; re-evaluation using stored inputs and selected IR; diff engine. No upstream client is constructed in replay code paths.
- **Persistence.** Reads events, decisions, policy versions. Writes `replay_runs` (analysis records).
- **Contracts.** Analytical replay is read-only under `GET /v1/replay/...` (replay design D-1: `/v1/replay/tasks/{task_id}/timeline`, `/reproduce`, `/compare?policy_version_id=`). Live re-execution is not part of that namespace; it requires an approval bound to the original call and its route is still to be decided (RP-05, replay design D-3).
- **Security boundaries.** Analytical mode has no upstream credentials in scope (RP-04). Live mode needs a separate role and approval (RP-05).
- **Failure modes.** Missing events, failed evidence verification (RP-06), evaluator version mismatch (reported).
- **Dependencies.** Guardrails, evidence, policy studio.
- **Observability.** `ab_replays{mode,result}`.
- **Acceptance.** RP-01..RP-06.
- **Live verification.** V-12.
- **Limitations.** Replay re-computes policy decisions. It does not re-observe the world; results of external effects come from recorded events. Decisions that depended on external state not captured in inputs cannot be reproduced.
- **DoD+.** Replay tests run with upstream access removed.

### 11 Cryptographic Evidence Vault (slice minimum, P1 full)

- **Problem.** Operator-controlled logs are not credible evidence.
- **Users and workflows.** Auditor exports evidence and verifies it offline. W10.
- **Requirements.** EV-01..EV-11. Slice delivers EV-01..EV-06, EV-08..EV-11. P1 adds rotation (EV-07), richer exports, external checkpoint anchoring option, in-browser verification.
- **Non-functional.** NF-03, NF-04.
- **Frontend.** Evidence browser (events, checkpoints, chain status), export button, verification report viewer, statement of limits.
- **Backend.** Ledger appender under advisory lock, checkpoint signer, export builder, separate verifier package.
- **Persistence.** `events`, `evidence_checkpoints`, `signing_keys` (public keys only), trigger guarding UPDATE/DELETE.
- **Contracts.** `POST /v1/evidence/exports` (returns bundle), CLI `ab-verify bundle.zip --trusted-key <file>`.
- **Algorithms.** ADR 0004.
- **Security boundaries.** The signing key is outside the database. The verifier is a separate package with a small dependency set.
- **Failure modes.** Append failure (operation denied), signer unavailable (calls deny, GR-11), key missing (service not ready).
- **Dependencies.** All modules emit events into it.
- **Observability.** `ab_ledger_length`, `ab_checkpoint_age_seconds`, `ab_evidence_verify_failures_total`.
- **Acceptance.** EV-01..EV-11, E2E-04.
- **Live verification.** V-01, V-13.
- **Limitations.** Tamper-evident, not immutable. See ADR 0004 for the exact undetectable cases. No claim of legal admissibility.
- **DoD+.** Verifier runs in a clean environment with only its own dependencies.

### 12 Restricted AI Security Analyst (P2)

- **Problem.** Investigating thousands of events by hand is slow, but a model with broad access would be a new attack surface.
- **Users and workflows.** Analyst asks "why was this call denied" or "what did this task touch" and gets an answer with citations. W9.
- **Requirements.** AN-01..AN-06.
- **Non-functional.** Disabled by default. Cost and latency are the model provider's and are reported, not promised.
- **Frontend.** Chat-style investigation panel; each claim shows its citations that open the evidence record; banner "AI generated, non-authoritative".
- **Backend.** Analyst is an MCP client of the gateway with its own task token and a read-only tool set (`evidence__get_events`, `evidence__get_call`, `policy__explain`). Citation validator. Redaction before data reaches the model.
- **Persistence.** `analyst_sessions`, messages with citations; all tool calls are normal gateway calls and evidence.
- **Security boundaries.** The analyst cannot mutate anything. Its input includes untrusted text from stored events, so it is subject to injection (AN-04). Deterministic authorization stays in the gateway.
- **Failure modes.** Model unavailable (feature unavailable, no effect on enforcement), uncitable claims (flagged), injection (contained by grant).
- **Dependencies.** Gateway, evidence, a model provider requiring credentials and possible cost. **Requires explicit user approval before integration.**
- **Observability.** `ab_analyst_requests{result}`, citation resolution rate.
- **Acceptance.** AN-01..AN-06.
- **Live verification.** V-14.
- **Limitations.** Model output can be wrong even when its citations resolve. It explains; it never decides.
- **DoD+.** Injection test corpus runs in CI against a deterministic stand-in model clearly labeled as a test double; real-model behavior is reported separately.

---

## 6. Experiences

### A. Cinematic product narrative

One continuous procedural 3D world, scroll-driven camera path, no section cuts: the problem (unbounded agents), architecture (gateway, policy, isolation, evidence), capabilities, call to action. Custom GLSL shaders, GPU particles, physically inspired lighting, Lenis smooth scrolling and GSAP ScrollTrigger timelines. Reduced-motion static alternative, non-WebGL fallback, keyboard navigation. All visuals are labeled illustrative and the page calls no operational API. Criteria NR-01..NR-06. Spec: `landing-narrative`.

### B. Operational application

Real-time event timeline and topology, policy workspace, task and authorization management, approvals, call investigation, evidence inspection, and (P1) verification lab, lineage and replay views. Everything displays API data. Spec: `command-center`, `policy-studio`, `human-authorization`.

The two experiences share a design system, tokens and typography. The operational UI uses the narrative's motifs (boundary surface, authorized and denied flows) as visual language, but renders only real data.

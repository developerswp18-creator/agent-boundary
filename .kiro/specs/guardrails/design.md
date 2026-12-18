# Runtime Guardrail Engine (Module 04): Design

Depends on the policy IR from `policy-studio`. Pure core: no dependency on FastAPI, SQLAlchemy or the MCP SDK.

## 1. Decision input

```json
{
  "schema": 1,
  "phase": "pre",
  "now": "2026-12-18T10:00:00Z",
  "task": {"id": "...", "calls_used": 3, "budget": 20, "grant_hash": "..."},
  "grant": {"...tool constraints for this tool..."},
  "call": {"tool": "filesystem__read_file", "args": {"path": "/fixtures/public/a.txt"},
           "args_hash": "...", "labels": ["restricted?"]},
  "approval": {"present": false, "binding_hash": null},
  "result": null
}
```

For `phase: post`, `result` carries `{bytes, labels, summary}` computed by the gateway from the upstream result and the catalog (not the raw body). `labels` on `call` come from the catalog applied to the normalized arguments (path prefix labels, table and column labels). The input is stored as-is in `decisions.input`.

## 2. Evaluation semantics

```
evaluate(ir, input) -> Decision{outcome, reasons[], rule_ids[]}
```

1. Evaluate grant constraints. Any violation yields a `grant_violation` reason and `deny`. (Grant is an upper bound.)
2. Select rules whose `phase` equals the input phase and whose `tools` match.
3. Evaluate each rule's condition tree. Unknown or malformed node: raise, caught at the boundary and converted to `deny: evaluator_error`.
4. If any matching rule is `deny`: outcome `deny`.
5. Else if any matching rule is `require_approval`: outcome `require_approval`, unless `input.approval.present` and `binding_hash` equals the recomputed binding for this call, in which case treat the rule as satisfied (counts as an allow).
6. Else if any matching rule is `allow` (or satisfied approval rule): outcome `allow`.
7. Else `deny: no_matching_rule`.
8. Post phase outcomes map to `deliver`, `redact`, `withhold`: a matching post `deny` rule withholds; redaction applies to labeled columns when the policy lists `redact` handling for that label in the catalog; a result larger than `limits.max_result_bytes` is withheld.

Reasons are sorted by rule id, so output is a deterministic function of input and IR. No evaluation depends on rule order or on dict iteration order.

The ADR 0003 sentence "otherwise an allow match is required" is clarified: a satisfied `require_approval` rule counts as the allow.

## 3. Time budget and robustness

Evaluation runs synchronously in-process. A cooperative step counter limits condition nodes visited (default 100,000). Exceeding it raises and yields `deny: evaluator_error`. The compile step bounds rule count, depth and size, so worst case is bounded by construction. No regular expressions in schema 1, so no ReDoS surface.

## 4. Path guard (GR-05)

Input: raw `path` string. Steps in order, any failure is a deny with a specific reason code:

1. Reject non-string, empty, longer than 1024 chars, containing NUL or control characters.
2. Normalize to NFC. Reject if NFC and NFKC forms differ in a way that changes path separators or dots (blocks fullwidth dot and slash tricks).
3. Reject backslashes. Require a leading `/` and treat it as relative to the fixtures root.
4. Split on `/`. Reject any `..` or `.` segment, empty segments collapse only for a single trailing slash.
5. Produce the canonical path string. Policy and grant prefix checks use component-wise prefix comparison (so `/fixtures/public-secret` is not under `/fixtures/public`).
6. Symlinks cannot be seen by a pure function. The upstream filesystem server enforces containment with `realpath` after resolution and refuses symlink escapes, and returns an error that the gateway maps to `upstream_error`. Both layers are tested (defense in depth). The pure guard alone is not claimed to prevent symlink escapes.

## 5. Database guard (GR-06)

Tool `postgres__select_rows` arguments: `table`, `columns[]`, `filters[]` (column, operator from a fixed set `eq|lt|le|gt|ge`, value), `limit`. Guard: table and every column must be in the catalog and grant allow-lists; operator in the fixed set; values typed scalars with size bound; `limit` clamped to `min(limit, grant.max_rows, policy.limits.max_rows)`. The clamp is recorded in the decision reasons (`limit_clamped`). Upstream builds SQL with `psycopg.sql.Identifier` for names (validated against its own allow-list again) and parameters for values. `ab_upstream` role limits the blast radius if all application checks fail.

## 6. Post-execution

The gateway computes `bytes`, and `labels` from the catalog and the returned structure (for postgres: labels of columns present; for files: labels of the path). Post evaluation yields deliver, redact (replace labeled column values with `"[redacted]"` before delivery and record that) or withhold (`result_withheld`). Limitation: no content scanning.

## 7. Storage and replay

`decisions(tool_call_id, phase, outcome, reasons JSON, input JSON, policy_version_id, ir_hash, evaluator_version)`. `evaluator_version` is a constant bumped on any semantic change, with a changelog. A re-evaluation endpoint loads input and the stored policy IR by hash and re-runs. If `evaluator_version` differs, the result is labeled "different evaluator version" and divergence is not an error by itself.

## 8. Security analysis

| Threat | Control |
|--------|---------|
| Path traversal and encoding tricks | Section 4 plus upstream realpath containment, corpus and Hypothesis tests |
| SQL injection | Section 5, identifier validation, parameters, role privileges |
| Evaluator bug allowing too much | Property tests, small pure implementation, planned OPA differential test (P1) |
| Policy DoS | Compile limits, step counter |
| Info leak through deny reasons | Agents see only code and rule ids. Details live in operator views |
| Approval substitution | Binding hash recomputed from the actual call in the evaluator |
| Dependence on a model | Structural test forbids LLM imports |

## 9. Observability

`ab_policy_decision_seconds{phase}`, `ab_decisions_total{phase,outcome}`, `ab_guard_denials_total{guard,reason}`. Events `policy.decided`, `guardrail.post_decided`.

## 10. Test plan

GR-01 unit. GR-02 Hypothesis: random rule sets, deny present implies deny, for all rule orders. GR-03 Hypothesis: evaluate twice and with shuffled dict order. GR-04 inject faults. GR-05 corpus of traversal strings (including Unicode and double encoding) plus Hypothesis path generator, plus integration with the symlink fixture. GR-06 injection corpus against real PostgreSQL. GR-07 integration. GR-08 store and re-evaluate. GR-09 benchmark. GR-10 import scan. GR-11 integration with induced failures.

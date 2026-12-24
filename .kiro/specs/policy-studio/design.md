# Visual Policy Studio (Module 03): Design

Shared: `policy_versions`, `policy_activation`, events in `core-slice/design.md`. The evaluator is specified in the `guardrails` spec. This spec owns the **document format, compiler, analyzer and lifecycle**.

## 1. Document format (schema 1)

```json
{
  "schema": 1,
  "name": "fixtures-default",
  "catalog": {
    "tables": {"customers": {"labels": [], "columns": {"email": ["pii"]}}},
    "paths": [{"prefix": "/fixtures/restricted/", "labels": ["restricted"]}]
  },
  "limits": {"max_result_bytes": 1048576, "max_rows": 100, "max_write_bytes": 8192},
  "rules": [
    {"id": "R1", "effect": "allow", "description": "Read public fixtures",
     "tools": ["filesystem__read_file", "filesystem__list_directory"],
     "when": {"all": [{"path_under": {"arg": "path", "prefixes": ["/fixtures/public/"]}}]}},
    {"id": "R2", "effect": "require_approval", "tools": ["filesystem__write_file", "postgres__insert_row"], "when": {"all": []}},
    {"id": "R3", "effect": "deny", "tools": ["*"],
     "when": {"any": [{"result_label_in": ["restricted"]}]}, "phase": "post"}
  ]
}
```

- `effect`: `allow | deny | require_approval`. `phase`: `pre` (default) or `post`.
- `tools`: exact names or `*`. No other globbing in schema 1, so analysis stays decidable.
- Conditions (closed vocabulary): `all`, `any`, `not`, `path_under{arg,prefixes}`, `arg_eq{arg,value}`, `arg_in{arg,values}`, `arg_le{arg,value}`, `table_in{tables}`, `columns_subset{allowed}`, `task_calls_le{value}`, `label_in{labels}` (data labels in arguments from the catalog), `result_label_in{labels}` (post only), `result_bytes_le{value}` (post only).
- Rule `id` unique, `[A-Za-z0-9_-]{1,32}`. Unknown fields, unknown condition names and wrong types are validation errors. Maximum 500 rules, depth 8, document size 256 KiB.

## 2. Compilation

`compile(doc) -> IR` is pure.

1. Validate (Pydantic, `extra=forbid`).
2. Normalize: sort rules by `id`, sort tool lists and prefix lists, normalize prefix paths (NFC, trailing slash, no `..`), de-duplicate. Evaluation semantics do not depend on rule order (deny-overrides), so sorting is semantics-preserving. A property test checks this.
3. Emit IR as a canonical structure; `ir_hash = SHA-256(JCS(IR))`. The `ir_hash` and `evaluator_version` identify the exact behavior.

## 3. Conflict analyzer

Operates on the decidable subset: tool sets, `path_under` prefixes, `arg_eq/in`, `table_in`. For each pair of rules with intersecting tool sets, compute whether condition regions overlap or contain each other (prefix containment, set intersection).

| Finding | Meaning | Severity |
|---------|---------|----------|
| `shadowed_allow` | An allow rule's whole region is covered by a deny rule | warning |
| `unreachable_rule` | A rule's region is empty (contradictory conditions) | warning |
| `approval_overlaps_allow` | An allow and a require_approval overlap on a region. Approval wins there | info |
| `no_default_coverage` | A tool in the registry has no rule that can allow it | info |
| `not_analyzable` | A condition outside the decidable subset prevented analysis | warning |

Errors (block activation): schema errors, duplicate ids, post-phase conditions in pre rules, references to unknown tools when the registry is non-empty.

## 4. Policy tests

`policy_tests` rows: `(policy_version_id, name, input JSON, expected_outcome, expected_rule_ids?)`. The runner calls the same `evaluate` as production with injected time. Result per case: pass or fail with actual outcome and reasons. A configurable gate refuses publish on failing tests.

## 5. Lifecycle

`draft -> published -> active | archived`. `policy_activation` has a single row; changing it is a transaction with the `policy.activated` event. Rollback is activation of an earlier published version. Each call reads the active version id from `policy_activation` inside its own transaction (a single-row read), so activation and rollback take effect on the next call with no staleness window. Only the compiled IR is cached, keyed by the immutable `ir_hash`. Calls record the `policy_version_id` they used.

## 6. API

`POST /v1/policies` (create draft), `PUT /v1/policies/{id}` (draft only), `POST /v1/policies/{id}/validate`, `POST /v1/policies/{id}/tests`, `POST /v1/policies/{id}/run-tests`, `POST /v1/policies/{id}/publish`, `GET /v1/policies`, `GET /v1/policies/{id}`, `POST /v1/policy-activations`, `GET /v1/policies/schema` (JSON Schema for the editor, generated from the Pydantic models; exported as `docs/product/policy-schema.v1.json`). There is no server diff route: the editor loads each version with `GET /v1/policies/{id}` and compares them in the browser (`apps/web/src/features/policy/PolicyDiff.tsx`).

## 7. Visual composer design (P0 follow-up)

Graph model: one node per rule with ports for tools, conditions and effect. ELK layered layout. Edits operate on the document model, and the graph is a projection of it, so round trip is by construction. Keyboard: arrow navigation between nodes, Enter to edit, Delete with confirmation, and a form-based side panel as the accessible editing path. The JSON editor and the canvas stay synchronized through the same store (Zustand).

## 8. Security analysis

- Policy documents are data and never executed. The condition vocabulary is closed.
- Resource limits (rules, depth, size) prevent pathological policies. Evaluation has a time budget (guardrails spec).
- Separation of duties: author cannot publish their own draft when `AB_POLICY_FOUR_EYES=true` (default true in non-dev profiles).
- Risk: a malicious or mistaken policy can allow too much. Controls: ceiling checks, tests, conflict analysis, events. Not a defense against a malicious publisher.

## 9. Failure modes

Invalid document (rejected with pointers). Activation of a policy that denies the operator API's own health checks cannot happen because operator routes are not governed by agent policy. Activating a policy that denies everything is allowed and has an obvious effect, shown in the confirmation dialog with counts of tools allowed.

## 10. Observability

`ab_policy_versions{status}`, events `policy.published`, `policy.activated`, histogram of validation time.

## 11. Test plan

PS-01 schema fuzz with Hypothesis. PS-02 property test over shuffled documents. PS-03 integration lifecycle. PS-04 labeled corpus of rule sets with expected findings. PS-05 run saved cases. PS-06 Vitest round trip plus Playwright. PS-07, PS-08 role and gate tests.

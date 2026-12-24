"""Pure, deterministic policy evaluator (ADR 0003, guardrails design 2).

No I/O, no clock, no randomness. Time and all context arrive in the input.
Any exception becomes a deny (fail closed) in ``evaluate_safe``.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from agent_boundary.policy.guards import path_under

MAX_STEPS = 100_000


class EvaluatorError(Exception):
    pass


@dataclass(frozen=True)
class Reason:
    code: str
    rule_id: str | None = None

    def as_dict(self) -> dict[str, Any]:
        return {"code": self.code, "rule_id": self.rule_id}


@dataclass(frozen=True)
class Decision:
    outcome: str  # pre: allow|deny|require_approval ; post: deliver|redact|withhold
    reasons: tuple[Reason, ...]

    @property
    def rule_ids(self) -> tuple[str, ...]:
        return tuple(sorted({r.rule_id for r in self.reasons if r.rule_id}))

    def as_dict(self) -> dict[str, Any]:
        return {"outcome": self.outcome, "reasons": [r.as_dict() for r in self.reasons]}


def _sorted(reasons: list[Reason]) -> tuple[Reason, ...]:
    return tuple(sorted(set(reasons), key=lambda r: (r.code, r.rule_id or "")))


class _Ctx:
    def __init__(self, inp: Mapping[str, Any]) -> None:
        call = inp.get("call", {})
        self.args: Mapping[str, Any] = call.get("args", {})
        self.labels = set(call.get("labels", []))
        self.calls_used = int(inp.get("task", {}).get("calls_used", 0))
        res = inp.get("result") or {}
        self.result_bytes = int(res.get("bytes", 0))
        self.result_labels = set(res.get("labels", []))
        self.steps = 0


def _tick(ctx: _Ctx) -> None:
    ctx.steps += 1
    if ctx.steps > MAX_STEPS:
        raise EvaluatorError("step budget exceeded")


def _scalar_eq(a: Any, b: Any) -> bool:
    return type(a) is type(b) and a == b


def eval_condition(node: Mapping[str, Any], ctx: _Ctx) -> bool:
    _tick(ctx)
    ((name, body),) = node.items()
    if name == "all":
        return all(eval_condition(c, ctx) for c in body)
    if name == "any":
        return any(eval_condition(c, ctx) for c in body)
    if name == "not":
        return not eval_condition(body, ctx)
    if name == "path_under":
        v = ctx.args.get(body["arg"])
        return isinstance(v, str) and any(path_under(v, p) for p in body["prefixes"])
    if name == "arg_eq":
        return body["arg"] in ctx.args and _scalar_eq(ctx.args[body["arg"]], body["value"])
    if name == "arg_in":
        v = ctx.args.get(body["arg"], _MISSING)
        return v is not _MISSING and any(_scalar_eq(v, x) for x in body["values"])
    if name == "arg_le":
        v = ctx.args.get(body["arg"])
        return isinstance(v, int) and not isinstance(v, bool) and v <= body["value"]
    if name == "table_in":
        return ctx.args.get("table") in body["tables"]
    if name == "columns_subset":
        cols = list(ctx.args.get("columns", [])) + list(ctx.args.get("values", {}))
        cols += [f.get("column") for f in ctx.args.get("filters", [])]
        return set(cols) <= set(body["allowed"])
    if name == "task_calls_le":
        return ctx.calls_used <= body["value"]
    if name == "label_in":
        return bool(ctx.labels & set(body["labels"]))
    if name == "result_label_in":
        return bool(ctx.result_labels & set(body["labels"]))
    if name == "result_bytes_le":
        return ctx.result_bytes <= body["value"]
    raise EvaluatorError(f"unknown condition {name}")


_MISSING = object()


def grant_violations(tool: str, args: Mapping[str, Any], grant_tool: Mapping[str, Any] | None
                     ) -> list[Reason]:
    """Grant constraints are an upper bound on every call (AZ-08, AZ-10)."""
    if grant_tool is None:
        return [Reason("tool_not_in_grant")]
    out: list[Reason] = []
    if "path_prefixes" in grant_tool:
        p = args.get("path")
        prefixes = grant_tool["path_prefixes"]
        if not (isinstance(p, str) and any(path_under(p, pre) for pre in prefixes)):
            out.append(Reason("path_outside_grant"))
    if "tables" in grant_tool:
        table = args.get("table")
        allowed = grant_tool["tables"].get(table)
        if allowed is None:
            out.append(Reason("table_outside_grant"))
        else:
            used = list(args.get("columns", [])) + list(args.get("values", {}))
            used += [f.get("column") for f in args.get("filters", [])]
            if not set(used) <= set(allowed):
                out.append(Reason("column_outside_grant"))
    if "task_ids" in grant_tool and args.get("task_id") not in grant_tool["task_ids"]:
        out.append(Reason("task_outside_grant"))
    if "through_seq" in grant_tool and not (
            isinstance(args.get("through_seq"), int)
            and args["through_seq"] <= grant_tool["through_seq"]):
        out.append(Reason("sequence_outside_grant"))
    if "max_rows" in grant_tool and args.get("limit", 0) > grant_tool["max_rows"]:
        out.append(Reason("limit_exceeds_grant"))
    if (
        tool == "filesystem__write_file"
        and "max_bytes" in grant_tool
        and len(str(args.get("content", "")).encode("utf-8")) > grant_tool["max_bytes"]
    ):
        out.append(Reason("write_exceeds_grant"))
    return out


def evaluate(ir: Mapping[str, Any], inp: Mapping[str, Any]) -> Decision:
    return _evaluate_post(ir, inp) if inp.get("phase") == "post" else _evaluate_pre(ir, inp)


def _matching(ir: Mapping[str, Any], tool: str, phase: str) -> list[Mapping[str, Any]]:
    return [
        r for r in ir["rules"]
        if r["phase"] == phase and ("*" in r["tools"] or tool in r["tools"])
    ]


def _evaluate_pre(ir: Mapping[str, Any], inp: Mapping[str, Any]) -> Decision:
    call = inp["call"]
    tool = call["tool"]
    ctx = _Ctx(inp)
    grant_tool = inp.get("grant_tool")

    violations = grant_violations(tool, ctx.args, grant_tool)
    limits = ir["limits"]
    if tool == "postgres__select_rows" and ctx.args.get("limit", 0) > limits["max_rows"]:
        violations.append(Reason("limit_exceeds_policy"))
    if (
        tool == "filesystem__write_file"
        and len(str(ctx.args.get("content", "")).encode("utf-8")) > limits["max_write_bytes"]
    ):
        violations.append(Reason("write_exceeds_policy"))
    if violations:
        return Decision("deny", _sorted(violations))

    matched: dict[str, list[Reason]] = {"deny": [], "require_approval": [], "allow": []}
    for r in _matching(ir, tool, "pre"):
        if eval_condition(r["when"], ctx):
            matched[r["effect"]].append(Reason("rule_matched", r["id"]))

    if matched["deny"]:
        return Decision("deny", _sorted(matched["deny"]))

    needs_approval = list(matched["require_approval"])
    if grant_tool and grant_tool.get("require_approval"):
        needs_approval.append(Reason("grant_requires_approval"))
    if needs_approval:
        appr = inp.get("approval") or {}
        satisfied = bool(
            appr.get("present")
            and appr.get("binding_hash")
            and appr.get("binding_hash") == call.get("binding_hash")
        )
        if not satisfied:
            return Decision("require_approval", _sorted(needs_approval))
        return Decision("allow", _sorted([*needs_approval, Reason("approval_satisfied")]))
    if matched["allow"]:
        return Decision("allow", _sorted(matched["allow"]))
    return Decision("deny", (Reason("no_matching_rule"),))


def _evaluate_post(ir: Mapping[str, Any], inp: Mapping[str, Any]) -> Decision:
    call = inp["call"]
    ctx = _Ctx(inp)
    reasons: list[Reason] = []
    if ctx.result_bytes > ir["limits"]["max_result_bytes"]:
        reasons.append(Reason("result_too_large"))
    gt = inp.get("grant_tool") or {}
    if "max_bytes" in gt and call["tool"] != "filesystem__write_file" \
            and ctx.result_bytes > gt["max_bytes"]:
        reasons.append(Reason("result_exceeds_grant"))
    for r in _matching(ir, call["tool"], "post"):
        if r["effect"] == "deny" and eval_condition(r["when"], ctx):
            reasons.append(Reason("rule_matched", r["id"]))
    if reasons:
        return Decision("withhold", _sorted(reasons))
    redact = set(ir["catalog"]["redact_labels"]) & ctx.result_labels
    if redact:
        return Decision("redact", _sorted([Reason(f"redact_label:{x}") for x in redact]))
    return Decision("deliver", ())


def evaluate_safe(ir: Mapping[str, Any], inp: Mapping[str, Any]) -> Decision:
    """Fail-closed wrapper: any error is a deny (pre) or withhold (post)."""
    try:
        return evaluate(ir, inp)
    except Exception: # every failure must fail closed
        outcome = "withhold" if inp.get("phase") == "post" else "deny"
        return Decision(outcome, (Reason("evaluator_error"),))

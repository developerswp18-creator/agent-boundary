"""Policy versions: draft, validate, test, publish, activate (policy-studio design)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from agent_boundary.domain.states import POLICY_TRANSITIONS, PolicyState, transition
from agent_boundary.persistence import ledger
from agent_boundary.persistence.db import Database
from agent_boundary.policy.analyzer import analyze
from agent_boundary.policy.compiler import EVALUATOR_VERSION, compile_policy
from agent_boundary.policy.document import PolicyInvalidError, validate_document
from agent_boundary.policy.evaluator import evaluate_safe


class PolicyError(Exception):
    def __init__(self, code: str, detail: str = "", status: int = 409) -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code, self.detail, self.status = code, detail, status


@dataclass(frozen=True)
class ActivePolicy:
    id: str
    ir: dict[str, Any]
    ir_hash: str


_ir_cache: dict[str, ActivePolicy] = {}


async def active_policy(conn: AsyncConnection) -> ActivePolicy | None:
    """Read the active version id inside the caller's transaction. Only immutable IR is cached."""
    row = (
        await conn.execute(
            text("SELECT pv.id::text, pv.ir_hash FROM policy_activation pa JOIN policy_versions"
                 " pv ON pv.id = pa.policy_version_id")
        )
    ).one_or_none()
    if row is None:
        return None
    pid = row[0]
    cached = _ir_cache.get(pid)
    if cached is None:
        ir = (await conn.execute(text("SELECT ir FROM policy_versions WHERE id ="
                                      " CAST(:i AS uuid)"), {"i": pid})).scalar_one()
        cached = _ir_cache[pid] = ActivePolicy(pid, ir, row[1])
    return cached


async def create_draft(db: Database, operator_id: str, key: str, document: Any) -> dict[str, Any]:
    issues = validate_document(document)
    async with db.begin() as conn:
        ver = (await conn.execute(
            text("SELECT coalesce(max(version), 0) + 1 FROM policy_versions WHERE policy_key = :k"),
            {"k": key})).scalar_one()
        pid = (await conn.execute(
            text("INSERT INTO policy_versions (policy_key, version, document, status, created_by)"
                 " VALUES (:k, :v, CAST(:d AS jsonb), 'draft', CAST(:o AS uuid))"
                 " RETURNING id::text"),
            {"k": key, "v": ver, "d": json.dumps(document), "o": operator_id})).scalar_one()
        await ledger.append(conn, [ledger.NewEvent(
            "policy.drafted", "operator", operator_id,
            {"policy_version_id": pid, "key": key, "version": ver, "valid": not issues})])
    return {"id": pid, "version": ver, "issues": [i.as_dict() for i in issues]}


_GET = (
    "SELECT id::text, policy_key, version, document, status, ir_hash, created_by::text"
    " FROM policy_versions WHERE id = CAST(:i AS uuid)"
)
_GET_LOCKED = _GET + " FOR UPDATE"


async def _get(conn: AsyncConnection, pid: str, lock: bool = False) -> Any:
    sql = (_GET_LOCKED if lock else _GET)
    row = (await conn.execute(text(sql), {"i": pid})).one_or_none()
    if row is None:
        raise PolicyError("policy_not_found", status=404)
    return row


async def update_draft(
    db: Database, operator_id: str, pid: str, document: Any
) -> list[dict[str, str]]:
    async with db.begin() as conn:
        row = await _get(conn, pid, lock=True)
        if row[4] != "draft":
            raise PolicyError("policy_not_draft", "only drafts can be edited")
        await conn.execute(text("UPDATE policy_versions SET document = CAST(:d AS jsonb) WHERE id"
                                " = CAST(:i AS uuid)"), {"d": json.dumps(document), "i": pid})
        await ledger.append(conn, [ledger.NewEvent(
            "policy.drafted", "operator", operator_id, {"policy_version_id": pid})])
    return [i.as_dict() for i in validate_document(document)]


async def validate(db: Database, pid: str) -> dict[str, Any]:
    async with db.begin() as conn:
        row = await _get(conn, pid)
    issues = validate_document(row[3])
    findings: list[dict[str, Any]] = []
    if not issues:
        findings = [f.as_dict() for f in analyze(compile_policy(row[3]).ir)]
    return {"issues": [i.as_dict() for i in issues], "findings": findings,
            "blocking": bool(issues)}


async def add_test(db: Database, pid: str, name: str, inp: dict[str, Any], expected: str) -> None:
    if expected not in ("allow", "deny", "require_approval", "deliver", "redact", "withhold"):
        raise PolicyError("test_invalid", "unknown expected outcome", 422)
    async with db.begin() as conn:
        await _get(conn, pid)
        await conn.execute(
            text("INSERT INTO policy_tests (policy_version_id, name, input, expected_outcome)"
                 " VALUES (CAST(:p AS uuid), :n, CAST(:i AS jsonb), :e) ON CONFLICT"
                 " (policy_version_id, name) DO UPDATE SET input = EXCLUDED.input,"
                 " expected_outcome = EXCLUDED.expected_outcome"),
            {"p": pid, "n": name, "i": json.dumps(inp), "e": expected})


async def run_tests(db: Database, pid: str) -> dict[str, Any]:
    """Run saved cases through the production evaluator."""
    async with db.begin() as conn:
        row = await _get(conn, pid)
        cases = (await conn.execute(
            text("SELECT name, input, expected_outcome FROM policy_tests WHERE policy_version_id"
                 " = CAST(:p AS uuid) ORDER BY name"), {"p": pid})).all()
    issues = validate_document(row[3])
    if issues:
        raise PolicyError("policy_invalid", "; ".join(i.message for i in issues[:3]), 422)
    ir = compile_policy(row[3]).ir
    results = []
    for name, inp, expected in cases:
        actual = evaluate_safe(ir, inp)
        results.append({"name": name, "expected": expected, "actual": actual.outcome,
                        "passed": actual.outcome == expected,
                        "reasons": [r.as_dict() for r in actual.reasons]})
    failed = sum(1 for r in results if not r["passed"])
    # Zero tests is "not_tested", never success: nothing has been demonstrated.
    status = "not_tested" if not results else ("failed" if failed else "passed")
    return {"status": status, "passed": status == "passed", "total": len(results),
            "failed": failed, "results": results, "evaluator_version": EVALUATOR_VERSION}


async def publish(db: Database, operator_id: str, pid: str, require_tests_pass: bool = False
                  ) -> dict[str, Any]:
    async with db.begin() as conn:
        row = await _get(conn, pid, lock=True)
        transition("policy", POLICY_TRANSITIONS, PolicyState(row[4]), PolicyState.PUBLISHED)
    issues = validate_document(row[3])
    if issues:
        raise PolicyError("policy_invalid", "; ".join(i.message for i in issues[:3]), 422)
    compiled = compile_policy(row[3])
    if require_tests_pass:
        tr = await run_tests(db, pid)
        if tr["status"] == "not_tested":
            raise PolicyError("policy_not_tested", "no test cases exist for this policy", 422)
        if tr["status"] != "passed":
            raise PolicyError("policy_tests_failing", f"{tr['failed']} test case(s) fail", 422)
    async with db.begin() as conn:
        await conn.execute(
            text("UPDATE policy_versions SET status = 'published', ir = CAST(:ir AS jsonb),"
                 " ir_hash = :h, published_by = CAST(:o AS uuid) WHERE id = CAST(:i AS uuid)"
                 " AND status = 'draft'"),
            {"ir": json.dumps(compiled.ir), "h": compiled.ir_hash, "o": operator_id, "i": pid})
        await ledger.append(conn, [ledger.NewEvent(
            "policy.published", "operator", operator_id,
            {"policy_version_id": pid, "ir_hash": compiled.ir_hash, "version": row[2]})])
    return {"id": pid, "ir_hash": compiled.ir_hash}


async def activate(db: Database, operator_id: str, pid: str) -> dict[str, Any]:
    """Activate a published version. Refused if validation fails (PS-08)."""
    async with db.begin() as conn:
        row = await _get(conn, pid, lock=True)
        if row[4] not in ("published", "archived"):
            raise PolicyError("policy_not_published", "publish the policy before activating it")
        if validate_document(row[3]):
            raise PolicyError("policy_invalid", "validation errors block activation", 422)
        prev = (await conn.execute(text("SELECT policy_version_id::text FROM policy_activation"
                                        " FOR UPDATE"))).scalar_one()
        if prev:
            await conn.execute(text("UPDATE policy_versions SET status = 'published' WHERE id ="
                                    " CAST(:i AS uuid) AND status = 'active'"), {"i": prev})
        await conn.execute(text("UPDATE policy_versions SET status = 'active' WHERE id ="
                                " CAST(:i AS uuid)"), {"i": pid})
        await conn.execute(
            text("UPDATE policy_activation SET policy_version_id = CAST(:i AS uuid),"
                 " activated_by = CAST(:o AS uuid), activated_at = now()"),
            {"i": pid, "o": operator_id})
        await ledger.append(conn, [ledger.NewEvent(
            "policy.activated", "operator", operator_id,
            {"policy_version_id": pid, "previous": prev, "ir_hash": row[5]})])
    return {"active": pid, "previous": prev}


async def list_versions(db: Database) -> list[dict[str, Any]]:
    async with db.begin() as conn:
        rows = (await conn.execute(text(
            "SELECT id::text, policy_key, version, status, ir_hash, created_at::text FROM"
            " policy_versions ORDER BY policy_key, version DESC"))).all()
    return [{"id": r[0], "key": r[1], "version": r[2], "status": r[3], "ir_hash": r[4],
             "created_at": r[5]} for r in rows]


async def get_version(db: Database, pid: str) -> dict[str, Any]:
    async with db.begin() as conn:
        row = await _get(conn, pid)
    return {"id": row[0], "key": row[1], "version": row[2], "document": row[3],
            "status": row[4], "ir_hash": row[5]}


__all__ = ["ActivePolicy", "PolicyError", "PolicyInvalidError", "active_policy"]

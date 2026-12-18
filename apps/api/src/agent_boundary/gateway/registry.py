"""Tool registry: discovery, pinning, drift quarantine (gateway design 4, GW-05, GW-12)."""

from __future__ import annotations

import hashlib
import json
from typing import Any

import jcs
from sqlalchemy import text

from agent_boundary.gateway.upstreams import ToolInfo
from agent_boundary.persistence import ledger
from agent_boundary.persistence.db import Database


def schema_hash(schema: dict[str, Any]) -> str:
    # jcs directly: JSON Schema may legitimately contain floats, unlike evidence envelopes.
    return hashlib.sha256(jcs.canonicalize(schema)).hexdigest()


class RegistryError(Exception):
    def __init__(self, code: str, detail: str = "", status: int = 409) -> None:
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code, self.detail, self.status = code, detail, status


async def register_upstream(db: Database, operator_id: str, name: str, command: str,
                            args: list[str], env_names: list[str],
                            confirm_change: bool = False) -> dict[str, Any]:
    """Register an upstream. Repeating an identical registration changes nothing.

    Changing the command, arguments or environment of an existing upstream changes what code
    the gateway runs, so it requires ``confirm_change`` and is recorded with old and new values.
    """
    async with db.begin() as conn:
        cur = (await conn.execute(
            text("SELECT id::text, command, args, env_names FROM upstreams WHERE name = :n"
                 " FOR UPDATE"), {"n": name})).one_or_none()
        if cur is None:
            uid = (await conn.execute(
                text("INSERT INTO upstreams (name, command, args, env_names) VALUES (:n, :c,"
                     " CAST(:a AS jsonb), CAST(:e AS jsonb)) RETURNING id::text"),
                {"n": name, "c": command, "a": json.dumps(args), "e": json.dumps(env_names)}
            )).scalar_one()
            await ledger.append(conn, [ledger.NewEvent(
                "upstream.registered", "operator", operator_id,
                {"upstream_id": uid, "name": name, "command": command, "args": args,
                 "env_names": env_names})])
            return {"id": uid, "changed": True, "created": True}
        same = cur[1] == command and list(cur[2]) == args and list(cur[3]) == env_names
        if same:
            return {"id": cur[0], "changed": False, "created": False}
        if not confirm_change:
            raise RegistryError(
                "upstream_definition_changed",
                "this registration changes the command, arguments or environment of an "
                "existing upstream; resend with confirm_change after review")
        await conn.execute(
            text("UPDATE upstreams SET command = :c, args = CAST(:a AS jsonb), env_names ="
                 " CAST(:e AS jsonb) WHERE id = CAST(:i AS uuid)"),
            {"c": command, "a": json.dumps(args), "e": json.dumps(env_names), "i": cur[0]})
        await ledger.append(conn, [ledger.NewEvent(
            "upstream.updated", "operator", operator_id,
            {"upstream_id": cur[0], "name": name,
             "old": {"command": cur[1], "args": list(cur[2]), "env_names": list(cur[3])},
             "new": {"command": command, "args": args, "env_names": env_names}})])
        return {"id": cur[0], "changed": True, "created": False}


async def sync_tools(db: Database, upstream_name: str, tools: list[ToolInfo]) -> list[str]:
    """Record discovered tools. Pinned tools whose schema changed are quarantined."""
    drifted: list[str] = []
    async with db.begin() as conn:
        uid = (await conn.execute(text("SELECT id::text FROM upstreams WHERE name = :n"),
                                  {"n": upstream_name})).scalar_one_or_none()
        if uid is None:
            return drifted
        for t in tools:
            q = f"{upstream_name}__{t.name}"
            h = schema_hash(t.input_schema)
            cur = (await conn.execute(
                text("SELECT status, schema_hash, observed_schema_hash FROM tool_registry WHERE"
                     " qualified_name = :q FOR UPDATE"), {"q": q})).one_or_none()
            if cur is None:
                await conn.execute(
                    text("INSERT INTO tool_registry (upstream_id, tool_name, qualified_name,"
                         " observed_schema_hash, observed_schema, observed_description, status)"
                         " VALUES (CAST(:u AS uuid), :t, :q, :h, CAST(:s AS jsonb), :d,"
                         " 'unpinned')"),
                    {"u": uid, "t": t.name, "q": q, "h": h, "s": json.dumps(t.input_schema),
                     "d": t.description[:2000]})
                continue
            if cur[2] == h:
                continue
            await conn.execute(
                text("UPDATE tool_registry SET observed_schema_hash = :h, observed_schema ="
                     " CAST(:s AS jsonb), observed_description = :d WHERE qualified_name = :q"),
                {"h": h, "s": json.dumps(t.input_schema), "d": t.description[:2000], "q": q})
            if cur[0] == "active" and cur[1] != h:
                await conn.execute(text("UPDATE tool_registry SET status = 'quarantined' WHERE"
                                        " qualified_name = :q"), {"q": q})
                drifted.append(q)
                evs = await ledger.append(conn, [ledger.NewEvent(
                    "schema.drift_detected", "system", "registry",
                    {"tool": q, "pinned_hash": cur[1], "observed_hash": h})])
                await conn.execute(
                    text("INSERT INTO alerts (rule, severity, message, dedupe_key, first_event_seq)"
                         " VALUES ('schema_drift', 'critical', :m, :k, :s) ON CONFLICT"
                         " (dedupe_key) DO NOTHING"),
                    {"m": f"Pinned schema of {q} changed; tool quarantined", "k":
                     f"schema_drift:{q}:{h}", "s": evs[0].seq})
    return drifted


async def pin_tool(db: Database, operator_id: str, qualified: str, description: str,
                   reviewed_hash: str, acknowledge_change: bool = False) -> dict[str, Any]:
    """Pin the currently observed schema after review.

    ``reviewed_hash`` must equal the observed hash, so a schema that changed after the reviewer
    looked cannot be pinned by accident. Re-pinning a quarantined or changed tool also needs
    ``acknowledge_change``. Pinning an unchanged, already pinned tool is a no-op.
    """
    if not description.strip() or len(description) > 1000:
        raise RegistryError("description_invalid", "write a description of up to 1000 chars", 422)
    async with db.begin() as conn:
        row = (await conn.execute(
            text("SELECT status, schema_hash, observed_schema_hash, pinned_description FROM"
                 " tool_registry WHERE qualified_name = :q FOR UPDATE"), {"q": qualified}
        )).one_or_none()
        if row is None:
            raise RegistryError("tool_not_found", status=404)
        status, pinned, observed, old_desc = row
        if reviewed_hash != observed:
            raise RegistryError("schema_changed_since_review",
                                "the observed schema differs from the one reviewed; review again")
        if status == "active" and pinned == observed and old_desc == description.strip():
            return {"tool": qualified, "schema_hash": observed, "status": "active",
                    "changed": False}
        changing = status == "quarantined" or (pinned is not None and pinned != observed)
        if changing and not acknowledge_change:
            raise RegistryError("schema_change_requires_acknowledgement",
                                "the pinned schema differs from the observed schema; "
                                "acknowledge_change is required")
        await conn.execute(
            text("UPDATE tool_registry SET pinned_schema = observed_schema, schema_hash ="
                 " observed_schema_hash, pinned_description = :d, status = 'active', pinned_at ="
                 " now(), pinned_by = CAST(:o AS uuid) WHERE qualified_name = :q"),
            {"d": description.strip(), "o": operator_id, "q": qualified})
        kind = "tool.repinned" if (pinned is not None) else "tool.pinned"
        await ledger.append(conn, [ledger.NewEvent(
            kind, "operator", operator_id,
            {"tool": qualified, "previous_hash": pinned, "schema_hash": observed,
             "previous_status": status, "acknowledged_change": changing})])
    return {"tool": qualified, "schema_hash": observed, "status": "active", "changed": True}


async def list_registry(db: Database) -> list[dict[str, Any]]:
    async with db.begin() as conn:
        rows = (await conn.execute(text(
            "SELECT u.name, r.qualified_name, r.status, r.schema_hash, r.observed_schema_hash,"
            " r.pinned_description, r.observed_description, r.pinned_schema, r.observed_schema"
            " FROM tool_registry r JOIN upstreams u ON u.id = r.upstream_id ORDER BY"
            " r.qualified_name"))).all()
    return [{"upstream": r[0], "tool": r[1], "status": r[2], "pinned_hash": r[3],
             "observed_hash": r[4], "pinned_description": r[5], "observed_description": r[6],
             "pinned_schema": r[7], "observed_schema": r[8],
             "drifted": r[3] is not None and r[3] != r[4]} for r in rows]

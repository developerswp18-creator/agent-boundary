"""Findings parsing and deterministic citation validation (AN-02).

The model's final reply is parsed into a fixed structure. Every evidence reference is then
checked against the database, inside the investigation's scope (one task, events up to the
snapshot sequence):

* format: ``seq:N``, ``seq:N-M`` (at most 200 wide), ``event:<uuid>``, ``hash:<64 hex>``,
  ``call:<uuid>``;
* existence within scope: a reference outside the task, after the snapshot or unknown is
  reported the same way (``unresolved``), so validation never reveals other records;
* retrieval: whether the record was actually returned to the analyst by a tool call in this
  investigation (``resolved_not_retrieved`` otherwise);
* signing: whether the event is covered by a signed evidence checkpoint;
* agreement: timeline entries must name the recorded event type at that sequence, and policy
  decision entries must match the recorded outcome and rule ids of that call.

A resolved reference shows that the cited record exists and was seen. It does not show that the
model's interpretation of it is correct; the UI says so.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from agent_boundary.observability.redaction import redact

UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
REF_SEQ = re.compile(r"^seq:(\d{1,18})(?:-(\d{1,18}))?$")
REF_EVENT = re.compile(rf"^event:({UUID})$")
REF_HASH = re.compile(r"^hash:([0-9a-f]{64})$")
REF_CALL = re.compile(rf"^call:({UUID})$")
MAX_RANGE = 200
MAX_ITEMS = 30
MAX_REFS = 10
MAX_STR = 600

SEEN_SEQ = re.compile(r'"(?:seq|first_seq|last_seq|first_event_seq)":(\d{1,18})')
SEEN_UUID = re.compile(UUID)
SEEN_HASH = re.compile(r"\b[0-9a-f]{64}\b")


@dataclass
class Retrieved:
    """Identifiers present in tool results the model actually received."""

    seqs: set[int] = field(default_factory=set)
    uuids: set[str] = field(default_factory=set)
    hashes: set[str] = field(default_factory=set)

    @staticmethod
    def scan(content: str) -> dict[str, list[Any]]:
        return {"seqs": sorted({int(m) for m in SEEN_SEQ.findall(content)})[:2000],
                "uuids": sorted(set(SEEN_UUID.findall(content)))[:2000],
                "hashes": sorted(set(SEEN_HASH.findall(content)))[:2000]}

    def add(self, scanned: dict[str, list[Any]]) -> None:
        self.seqs.update(int(s) for s in scanned.get("seqs", []))
        self.uuids.update(scanned.get("uuids", []))
        self.hashes.update(scanned.get("hashes", []))


def _s(v: Any, n: int = MAX_STR) -> str:
    return redact(str(v))[:n] if v is not None else ""


def _refs(v: Any) -> list[str]:
    if not isinstance(v, list):
        return []
    return [str(r).strip()[:120] for r in v[:MAX_REFS] if isinstance(r, str | int)]


def _strs(v: Any) -> list[str]:
    return [_s(x) for x in v[:10] if isinstance(x, str) and x.strip()] if isinstance(v, list) \
        else []


def parse_findings(content: str) -> dict[str, Any] | None:
    """The model's structured reply, bounded and redacted. None when it is not the structure."""
    raw = content.strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```[a-zA-Z]*\s*|\s*```$", "", raw)
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        data = json.loads(raw[start:end + 1])
    except ValueError:
        return None
    if not isinstance(data, dict) or not isinstance(data.get("summary"), str):
        return None

    def items(key: str) -> list[dict[str, Any]]:
        v = data.get(key)
        return [x for x in v[:MAX_ITEMS] if isinstance(x, dict)] if isinstance(v, list) else []

    return {
        "summary": _s(data["summary"], 1500),
        "facts": [{"statement": _s(x.get("statement")), "citations": _refs(x.get("citations"))}
                  for x in items("facts") if x.get("statement")],
        "timeline": [{"seq": x.get("seq") if isinstance(x.get("seq"), int)
                      and not isinstance(x.get("seq"), bool) else None,
                      "event_type": _s(x.get("event_type"), 64),
                      "description": _s(x.get("description"))} for x in items("timeline")],
        "policy_decisions": [{"call_id": _s(x.get("call_id"), 64).lower() or None,
                              "outcome": _s(x.get("outcome"), 32),
                              "rule_ids": [_s(r, 64) for r in x.get("rule_ids", [])[:20]]
                              if isinstance(x.get("rule_ids"), list) else [],
                              "statement": _s(x.get("statement")),
                              "citations": _refs(x.get("citations"))}
                             for x in items("policy_decisions")],
        "implications": _strs(data.get("implications")),
        "suggested_review": _strs(data.get("suggested_review")),
        "uncertainty": _strs(data.get("uncertainty")),
    }


_EVENT_BASE = ("SELECT seq, id::text, type, encode(event_hash, 'hex') FROM events WHERE task_id ="
               " CAST(:t AS uuid) AND seq <= :through AND ")
_EVENT_SQL = {
    "range": _EVENT_BASE + "seq BETWEEN :a AND :b ORDER BY seq LIMIT 201",
    "seq": _EVENT_BASE + "seq = :s",
    "id": _EVENT_BASE + "id = CAST(:i AS uuid)",
    "hash": _EVENT_BASE + "event_hash = decode(:h, 'hex')",
}


class Validator:
    def __init__(self, conn: AsyncConnection, task_id: str, through_seq: int,
                 retrieved: Retrieved) -> None:
        self.conn, self.task_id, self.through_seq, self.seen = conn, task_id, through_seq, retrieved
        self.signed_through: int | None = None

    async def _signed(self) -> int | None:
        if self.signed_through is None:
            self.signed_through = (await self.conn.execute(text(
                "SELECT coalesce(max(seq_through), 0) FROM evidence_checkpoints"))).scalar_one()
        return self.signed_through

    async def _events(self, by: str, params: dict[str, Any]) -> list[tuple[int, str, str, str]]:
        """Events of the scope task up to the snapshot, selected by one fixed clause."""
        rows = (await self.conn.execute(text(_EVENT_SQL[by]),
                                        {"t": self.task_id, "through": self.through_seq,
                                         **params})).all()
        return [(int(r[0]), r[1], r[2], r[3]) for r in rows]

    async def ref(self, ref: str) -> dict[str, Any]:
        r = ref.strip().lower()
        out: dict[str, Any] = {"ref": ref, "seqs": [], "signed": None, "call_id": None}
        if m := REF_SEQ.match(r):
            a = int(m.group(1))
            b = int(m.group(2)) if m.group(2) else a
            if b < a or b - a >= MAX_RANGE:
                return {**out, "status": "invalid_range"}
            if a > self.through_seq:
                return {**out, "status": "after_snapshot"}
            evs = await self._events("range", {"a": a, "b": b})
        elif m := REF_EVENT.match(r):
            evs = await self._events("id", {"i": m.group(1)})
        elif m := REF_HASH.match(r):
            evs = await self._events("hash", {"h": m.group(1)})
        elif m := REF_CALL.match(r):
            cid = m.group(1)
            hit = (await self.conn.execute(text(
                "SELECT 1 FROM tool_calls c WHERE c.id = CAST(:c AS uuid) AND c.task_id ="
                " CAST(:t AS uuid) AND EXISTS (SELECT 1 FROM events e WHERE e.call_id = c.id AND"
                " e.seq <= :through)"),
                {"c": cid, "t": self.task_id, "through": self.through_seq})).first()
            if hit is None:
                return {**out, "status": "unresolved"}
            return {**out, "call_id": cid, "status": "resolved" if cid in self.seen.uuids
                    else "resolved_not_retrieved"}
        else:
            return {**out, "status": "invalid_format"}
        if not evs:
            return {**out, "status": "unresolved"}
        seqs = [e[0] for e in evs]
        seen = any(s in self.seen.seqs or i in self.seen.uuids or h in self.seen.hashes
                   for s, i, _t, h in evs)
        signed = max(seqs) <= (await self._signed() or 0)
        return {**out, "seqs": seqs[:MAX_RANGE], "types": sorted({e[2] for e in evs}),
                "signed": signed, "status": "resolved" if seen else "resolved_not_retrieved"}

    async def _support(self, refs: list[str]) -> tuple[str, list[dict[str, Any]]]:
        checked = [await self.ref(r) for r in refs]
        ok = [c for c in checked if c["status"] == "resolved"]
        if not refs or not ok:
            return "unsupported", checked
        return ("references_resolved" if len(ok) == len(checked) else "partially_resolved"), \
            checked

    async def validate(self, findings: dict[str, Any]) -> dict[str, Any]:
        facts = []
        for f in findings["facts"]:
            status, refs = await self._support(f["citations"])
            facts.append({**f, "status": status, "references": refs})
        timeline = []
        for t in findings["timeline"]:
            if t["seq"] is None or t["seq"] > self.through_seq:
                timeline.append({**t, "status": "unresolved", "recorded_type": None})
                continue
            evs = await self._events("seq", {"s": t["seq"]})
            if not evs:
                timeline.append({**t, "status": "unresolved", "recorded_type": None})
            else:
                rec = evs[0][2]
                timeline.append({**t, "recorded_type": rec, "signed": evs[0][0] <= (
                    await self._signed() or 0),
                    "status": "matches_record" if rec == t["event_type"] else "type_mismatch"})
        decisions = []
        for d in findings["policy_decisions"]:
            status, refs = await self._support(d["citations"])
            agreement = "not_checked"
            if d["call_id"]:
                rows = (await self.conn.execute(text(
                    "SELECT d.phase, d.outcome, d.reasons FROM decisions d JOIN tool_calls c ON"
                    " c.id = d.tool_call_id WHERE c.id = CAST(:c AS uuid) AND c.task_id ="
                    " CAST(:t AS uuid) AND EXISTS (SELECT 1 FROM events e WHERE e.call_id = c.id"
                    " AND e.seq <= :through)"),
                    {"c": d["call_id"] if re.fullmatch(UUID, d["call_id"]) else
                     "00000000-0000-0000-0000-000000000000", "t": self.task_id,
                     "through": self.through_seq})).all()
                if not rows:
                    agreement = "unresolved"
                else:
                    outcomes = {r[1] for r in rows}
                    rule_ids = {x.get("rule_id") for r in rows for x in (r[2] or [])
                                if isinstance(x, dict) and x.get("rule_id")}
                    agreement = ("matches_record" if d["outcome"] in outcomes
                                 and set(d["rule_ids"]) <= rule_ids else "mismatch")
            decisions.append({**d, "status": status, "agreement": agreement,
                              "references": refs})
        all_refs = [r for x in facts + decisions for r in x["references"]]
        counts: dict[str, int] = {}
        for r in all_refs:
            counts[r["status"]] = counts.get(r["status"], 0) + 1
        unsigned = sorted({s for r in all_refs if r.get("signed") is False for s in r["seqs"]})
        return {
            "status": "validated",
            "facts": facts, "timeline": timeline, "policy_decisions": decisions,
            "reference_counts": counts,
            "unsupported_items": sum(1 for x in facts + decisions if x["status"] == "unsupported"),
            "coverage": {"signed_through_seq": await self._signed(),
                         "cited_unsigned_seqs": unsigned[:50]},
        }

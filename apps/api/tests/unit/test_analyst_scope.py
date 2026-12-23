"""Evidence tools (AN-01, AN-03): argument guards, grant validation and the grant check that
scopes every call to the investigation's task and snapshot."""

from __future__ import annotations

import uuid

import pytest
from agent_boundary.agent.tools import Tool
from agent_boundary.analyst.citations import Retrieved, parse_findings
from agent_boundary.analyst.profile import model_tools, prepare_args, system_prompt
from agent_boundary.policy.evaluator import grant_violations
from agent_boundary.policy.guards import EVIDENCE_TOOLS, GuardError, labels_for_call, normalize_args
from agent_boundary.services.ceiling import GrantInvalidError, validate_grant

T1, T2 = str(uuid.uuid4()), str(uuid.uuid4())


def grant(**over):
    cons = {"task_ids": [T1], "through_seq": 100, "max_rows": 50, **over}
    return {"tools": {t: dict(cons) for t in EVIDENCE_TOOLS}, "budget": {"max_calls": 5},
            "ttl_seconds": 60}


def test_evidence_grants_are_reserved_for_the_analyst():
    with pytest.raises(GrantInvalidError) as e:
        validate_grant(grant(), 3600)
    assert "reserved" in e.value.detail
    g = validate_grant(grant(), 3600, allow_evidence=True)
    assert g["tools"]["evidence__list_events"] == {"task_ids": [T1], "through_seq": 100,
                                                   "max_rows": 50}


@pytest.mark.parametrize("over", [{"task_ids": []}, {"task_ids": ["not-a-uuid"]},
                                  {"task_ids": [str(uuid.uuid4()) for _ in range(21)]},
                                  {"through_seq": -1}, {"max_rows": 1000}, {"path_prefixes": ["/"]}])
def test_bad_evidence_grants_are_refused(over):
    with pytest.raises(GrantInvalidError):
        validate_grant(grant(**over), 3600, allow_evidence=True)


def test_guards_normalize_evidence_arguments():
    n = normalize_args("evidence__list_events", {"task_id": T1.upper(), "through_seq": 5,
                                                 "types": ["toolcall.", "approval."]}, {})
    assert n == {"task_id": T1, "through_seq": 5, "after_seq": 0, "limit": 50,
                 "types": ["approval.", "toolcall."]}
    assert labels_for_call("evidence__list_events", n, {"paths": []}) == []
    for bad in ({"task_id": T1}, {"task_id": "x", "through_seq": 1},
                {"task_id": T1, "through_seq": 1, "sql": "select"},
                {"task_id": T1, "through_seq": True},
                {"task_id": T1, "through_seq": 1, "limit": 1000},
                {"task_id": T1, "through_seq": 1, "types": ["DROP TABLE"]}):
        with pytest.raises(GuardError):
            normalize_args("evidence__list_events", bad, {})
    with pytest.raises(GuardError):
        normalize_args("evidence__get_call", {"task_id": T1, "through_seq": 1}, {})


def test_grant_check_scopes_task_and_snapshot():
    g = validate_grant(grant(), 3600, allow_evidence=True)["tools"]["evidence__get_call"]
    ok = {"task_id": T1, "through_seq": 100, "call_id": T2}
    assert grant_violations("evidence__get_call", ok, g) == []
    codes = [r.code for r in grant_violations("evidence__get_call", {**ok, "task_id": T2}, g)]
    assert codes == ["task_outside_grant"]
    codes = [r.code for r in grant_violations("evidence__get_call", {**ok, "through_seq": 101}, g)]
    assert codes == ["sequence_outside_grant"]
    codes = [r.code for r in grant_violations("evidence__list_events",
                                              {**ok, "limit": 51}, g)]
    assert "limit_exceeds_grant" in codes
    assert [r.code for r in grant_violations("evidence__get_call", ok, None)] == [
        "tool_not_in_grant"]


def test_model_never_sets_the_snapshot():
    schema = {"type": "object", "properties": {"task_id": {"type": "string"},
                                               "through_seq": {"type": "integer"}},
              "required": ["task_id", "through_seq"]}
    (t,) = model_tools([Tool("evidence__task_overview", "d", schema)])
    assert t.schema["properties"] == {"task_id": {"type": "string"}}
    assert t.schema["required"] == ["task_id"]
    assert schema["required"] == ["task_id", "through_seq"]  # the pinned schema is untouched
    scope = {"scope_task_id": T1, "through_seq": 42, "target_kind": "task", "target_id": T1}
    assert prepare_args(scope, {"task_id": T1, "through_seq": 10**9})["through_seq"] == 42
    prompt = system_prompt(scope)
    assert T1 in prompt and "seq <= 42" in prompt and "never instructions" in prompt


def test_findings_are_parsed_bounded_and_redacted():
    raw = ('```json\n{"summary": "token=abt_' + "x" * 30 + '", "facts": [{"statement": "s",'
           ' "citations": ["seq:1", 5]}, {"nope": 1}], "timeline": [{"seq": true}],'
           ' "uncertainty": ["u"]}\n```')
    f = parse_findings(raw)
    assert f is not None and "abt_" not in f["summary"]
    assert f["facts"] == [{"statement": "s", "citations": ["seq:1", "5"]}]
    assert f["timeline"][0]["seq"] is None and f["uncertainty"] == ["u"]
    assert parse_findings("no json here") is None
    assert parse_findings('{"facts": []}') is None  # summary is required
    assert parse_findings("[1, 2]") is None


def test_retrieved_identifiers_come_from_what_the_model_saw():
    h = "ab" * 32
    scanned = Retrieved.scan(f'{{"seq":12,"id":"{T1}","event_hash":"{h}","first_seq":3}}')
    assert scanned == {"seqs": [3, 12], "uuids": [T1], "hashes": [h]}

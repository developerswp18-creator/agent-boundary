import { describe, expect, it } from "vitest";
import { agreementText, canCancel, coverageLine, LABEL, refLink, refText, supportText, type Investigation, type Reference, type Validation } from "@/features/analyst/model";

const ref = (over: Partial<Reference>): Reference => ({ ref: "seq:1", status: "resolved", seqs: [1], signed: true, call_id: null, ...over });

const inv = (over: Partial<Investigation> = {}): Investigation => ({
  id: "i1", run_id: "r1", requested_by: "op1", requested_by_username: "dev-auditor", target: { kind: "task", id: "t1" }, scope_task_id: "t1",
  analyst_task_id: "a1", through_seq: 10, validation: null, created_at: "2026-01-01T00:00:00Z", completed_at: null, state: "awaiting_model", code: null,
  question: "q", model: "m", provider: "groq", usage: { model_requests: 1, max_model_requests: 6, tool_calls: 0, max_tool_calls: 10, prompt_tokens: null, completion_tokens: null },
  cancel_requested: false, summary: null, finished_at: null, terminal: false, label: LABEL, ...over,
});

describe("security analyst view model", () => {
  it("carries the exact non-authoritative label", () => {
    expect(LABEL).toBe("AI-generated analysis. Non-authoritative. Review the referenced evidence.");
  });

  it("explains every reference status without claiming proof", () => {
    expect(refText("resolved")).toEqual(["Record found in scope and seen by the analyst", "ok"]);
    expect(refText("resolved_not_retrieved")[1]).toBe("hold");
    for (const s of ["unresolved", "after_snapshot", "invalid_format", "invalid_range"]) expect(refText(s)[1]).toBe("deny");
    expect(supportText("unsupported")).toEqual(["Unsupported: no resolved reference", "deny"]);
    expect(agreementText("mismatch")[1]).toBe("deny");
    expect(agreementText("type_mismatch")[1]).toBe("deny");
    expect(agreementText("matches_record")[1]).toBe("ok");
  });

  it("links only to records that exist in the app", () => {
    expect(refLink(ref({ call_id: "c1", seqs: [] }), "t1")).toBe("/app/calls/c1");
    expect(refLink(ref({}), "t1")).toBe("/app/tasks/t1");
    expect(refLink(ref({ status: "unresolved", seqs: [] }), "t1")).toBeNull();
  });

  it("summarizes validation honestly", () => {
    expect(coverageLine(null)).toBe("No findings yet.");
    expect(coverageLine({ status: "unstructured", reference_counts: {}, unsupported_items: 0 })).toContain("nothing was validated");
    const v: Validation = { status: "validated", reference_counts: { resolved: 3, unresolved: 1, invalid_format: 1 }, unsupported_items: 2, coverage: { signed_through_seq: 5, cited_unsigned_seqs: [7] } };
    expect(coverageLine(v)).toBe("3 of 5 references resolved · 2 unsupported items · 1 cited event is not yet covered by a signed checkpoint");
  });

  it("offers cancel to the requester or an admin while running", () => {
    expect(canCancel(inv(), { id: "op1", roles: ["auditor"] })).toBe(true);
    expect(canCancel(inv(), { id: "op2", roles: ["auditor"] })).toBe(false);
    expect(canCancel(inv(), { id: "op2", roles: ["admin"] })).toBe(true);
    expect(canCancel(inv({ terminal: true, state: "completed" }), { id: "op1", roles: [] })).toBe(false);
  });
});

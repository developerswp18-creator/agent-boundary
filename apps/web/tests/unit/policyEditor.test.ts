import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { TestCaseTable, type TestReport } from "@/features/policy/TestCaseTable";
import { describe, expect, it } from "vitest";
import { initialState, isDirty, planSave, reducer, sameDocument, type EditorState, type Source } from "@/lib/policyEditor";

const src = (key: string, version = 1, status = "published"): Source => ({ id: `id-${key}-${version}`, key, version, status });
let n = 0;
const load = (s: EditorState, source: Source, document: unknown = { schema: 1, name: source.key, rules: [] }) => {
  const token = ++n;
  return reducer(reducer(s, { type: "load_start", token }), { type: "load_ok", token, source, document });
};

describe("policy editor state", () => {
  it("defaults the destination to the loaded key, not a stale default", () => {
    const s = load(initialState, src("payments"));
    expect(s.destKey).toBe("payments");
    expect(planSave(s)).toEqual({ ok: true, key: "payments", kind: "new_version" });
  });

  it("switching to another policy retargets the destination", () => {
    const b = load(load(initialState, src("payments")), src("reports", 3));
    expect(b.destKey).toBe("reports");
    expect(b.source?.version).toBe(3);
  });

  it("ignores a late response from an earlier load (rapid switching)", () => {
    const t1 = ++n;
    const s0 = reducer(initialState, { type: "load_start", token: t1 });
    const t2 = ++n;
    const s1 = reducer(s0, { type: "load_start", token: t2 });
    const afterNew = reducer(s1, { type: "load_ok", token: t2, source: src("b"), document: { schema: 1, name: "b", rules: [] } });
    const afterStale = reducer(afterNew, { type: "load_ok", token: t1, source: src("a"), document: { schema: 1, name: "a", rules: [] } });
    expect(afterStale.source?.key).toBe("b");
    expect(afterStale.destKey).toBe("b");
  });

  it("does not let the destination drift from the source without an explicit Save As", () => {
    const s = load(initialState, src("payments"));
    expect(reducer(s, { type: "set_dest", key: "other" }).destKey).toBe("payments");
    const sa = reducer(reducer(s, { type: "begin_save_as" }), { type: "set_dest", key: "other" });
    expect(planSave(sa)).toEqual({ ok: true, key: "other", kind: "save_as" });
    expect(reducer(sa, { type: "cancel_save_as" }).destKey).toBe("payments");
  });

  it("refuses a cross-policy save that was not requested as Save As", () => {
    const s: EditorState = { ...load(initialState, src("payments")), destKey: "other" };
    expect(planSave(s).ok).toBe(false);
  });

  it("tracks unsaved changes, ignoring formatting only", () => {
    const s = load(initialState, src("payments"), { schema: 1, name: "p", rules: [] });
    expect(isDirty(s)).toBe(false);
    expect(isDirty(reducer(s, { type: "edit", text: JSON.stringify({ schema: 1, name: "p", rules: [] }) }))).toBe(false);
    expect(isDirty(reducer(s, { type: "edit", text: JSON.stringify({ schema: 1, name: "q", rules: [] }) }))).toBe(true);
  });

  it("keeps invalid JSON as text, reports it, and recovers once fixed", () => {
    const bad = reducer(load(initialState, src("payments")), { type: "edit", text: "{ nope" });
    expect(isDirty(bad)).toBe(true);
    expect(planSave(bad).ok).toBe(false);
    expect(planSave(reducer(bad, { type: "edit", text: '{"schema":1,"name":"p","rules":[]}' })).ok).toBe(true);
  });

  it("marks the editor clean after a save and follows the saved version", () => {
    const s = reducer(load(initialState, src("payments")), { type: "edit", text: '{"schema":1,"name":"changed","rules":[]}' });
    const saved = reducer(s, { type: "saved", source: src("payments", 2, "draft") });
    expect(isDirty(saved)).toBe(false);
    expect(saved.source).toMatchObject({ version: 2, status: "draft" });
  });

  it("validates the key and treats a blank editor as a new policy", () => {
    expect(planSave({ ...initialState, destKey: "Bad Key" }).ok).toBe(false);
    expect(planSave({ ...initialState, destKey: "good-key" })).toEqual({ ok: true, key: "good-key", kind: "new_policy" });
  });

  it("preserves unsupported fields through load", () => {
    const doc = { schema: 1, name: "p", future_field: { a: [1, 2] }, rules: [{ id: "R1", effect: "deny", tools: ["*"], extra: true }] };
    expect(JSON.parse(load(initialState, src("p"), doc).text)).toEqual(doc);
  });

  it("a new document invalidates a load still in flight", () => {
    const t = ++n;
    const loading = reducer(initialState, { type: "load_start", token: t });
    const fresh = reducer(loading, { type: "new_document" });
    const late = reducer(fresh, { type: "load_ok", token: t, source: src("old"), document: {} });
    expect(late.source).toBeNull();
  });

  it("sameDocument compares parsed values", () => {
    expect(sameDocument('{"a":1}', '{ "a": 1 }')).toBe(true);
    expect(sameDocument('{"a":1}', '{"a":2}')).toBe(false);
  });
});

describe("saved case results", () => {
  const markup = (report: TestReport) => renderToStaticMarkup(createElement(TestCaseTable, { report }));

  it("keeps the expected and actual decisions distinct and uses the returned per-case status", () => {
    const html = markup({
      evaluator_version: "unit-fixture", status: "failed", total: 2, failed: 1,
      results: [
        { name: "read <public>", expected: "allow", actual: "deny", passed: false, reasons: [{ code: "blocked" }] },
        { name: "hold", expected: "require_approval", actual: "require_approval", passed: true, reasons: [] },
      ],
    });
    expect(html).toContain('aria-label="Saved policy test results"');
    expect(html).toContain("1 of 2 cases passed");
    const rows = html.split("</thead>")[1]!.split("</tr>");
    expect(rows[0]).toMatch(/read &lt;public&gt;.*>allow<.*>deny<.*>Failed</);
    expect(rows[0]).toContain("blocked");
    expect(rows[1]).toMatch(/>hold<.*>require_approval<.*>require_approval<.*>Passed</);
  });

  it("marks an empty suite as untested and never presents a success badge", () => {
    const html = markup({
      evaluator_version: "unit-fixture", status: "not_tested", total: 0, failed: 0, results: [],
    });
    expect(html).toContain("Not tested");
    expect(html).not.toContain("Passed");
    expect(html).not.toContain("<table");
  });
});

import { describe, expect, it } from "vitest";
import {
  addRule, conditionOf, documentToGraph, graphToDocument, parseDoc, removeRule, simpleOf, updateRule,
  type PolicyDoc, type Rule,
} from "../../src/lib/policyGraph";

// Deterministic PRNG so the randomized round-trip test is reproducible.
function rng(seed: number) {
  let s = seed;
  return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 2 ** 32);
}

function randomDoc(r: () => number): PolicyDoc {
  const tools = ["filesystem__read_file", "filesystem__write_file", "postgres__select_rows", "*"];
  const effects = ["allow", "deny", "require_approval"] as const;
  const rules: Rule[] = Array.from({ length: Math.floor(r() * 8) }, (_, i) => {
    const rule: Rule = { id: `r${i}`, effect: effects[Math.floor(r() * 3)]!, tools: [tools[Math.floor(r() * 4)]!] };
    if (r() > 0.3) rule.when = r() > 0.5 ? { all: [{ path_under: { arg: "path", prefixes: ["/a", "/b"] } }] } : { any: [{ arg_eq: { arg: "x", value: Math.floor(r() * 9) } }, { not: { label_in: { labels: ["pii"] } } }] };
    if (r() > 0.6) rule.description = `rule ${i}`;
    if (r() > 0.8) rule["futureField"] = { nested: [1, 2, { z: null }] }; // unknown fields must survive
    return rule;
  });
  const doc: PolicyDoc = { schema: 1, name: "p", rules };
  if (r() > 0.5) doc["catalog"] = { tables: { t: { columns: { c: ["pii"] } } }, paths: [], redact_labels: ["pii"] };
  if (r() > 0.5) doc["limits"] = { max_rows: 10 };
  return doc;
}

describe("policy graph round trip (PS-06)", () => {
  it("document -> graph -> document is lossless for 300 random documents", () => {
    const r = rng(42);
    for (let i = 0; i < 300; i++) {
      const doc = randomDoc(r);
      expect(graphToDocument(documentToGraph(doc))).toEqual(doc);
    }
  });
  it("graph -> document -> graph reproduces the same graph", () => {
    const r = rng(7);
    for (let i = 0; i < 100; i++) {
      const g = documentToGraph(randomDoc(r));
      expect(documentToGraph(graphToDocument(g))).toEqual(g);
    }
  });
  it("does not alias the input: editing the graph never mutates the source document", () => {
    const doc: PolicyDoc = { schema: 1, name: "p", rules: [{ id: "A", effect: "allow", tools: ["*"] }] };
    const g = documentToGraph(doc);
    const n = g.nodes[1];
    if (n && n.kind === "rule") n.rule.effect = "deny";
    expect(doc.rules[0]!.effect).toBe("allow");
  });
  it("rule order is the order of edges, so reordering edges reorders rules", () => {
    const doc: PolicyDoc = { schema: 1, name: "p", rules: [{ id: "A", effect: "allow", tools: ["*"] }, { id: "B", effect: "deny", tools: ["*"] }] };
    const g = documentToGraph(doc);
    g.edges.reverse();
    expect(graphToDocument(g).rules.map((x) => x.id)).toEqual(["B", "A"]);
  });
});

describe("composer edits", () => {
  const base: PolicyDoc = { schema: 1, name: "p", rules: [{ id: "R1", effect: "allow", tools: ["*"], when: { all: [] } }] };
  it("adds rules with unique ids and removes them", () => {
    let d = addRule(base);
    d = addRule(d);
    expect(new Set(d.rules.map((r) => r.id)).size).toBe(3);
    expect(removeRule(d, 0).rules.map((r) => r.id)).toEqual(["R2", "R3"]);
  });
  it("updates only the targeted rule and preserves unknown fields", () => {
    const d: PolicyDoc = { ...base, rules: [{ ...base.rules[0]!, futureField: 1 }, { id: "R2", effect: "deny", tools: ["*"] }] };
    const u = updateRule(d, 1, { effect: "allow" });
    expect(u.rules[0]).toEqual(d.rules[0]);
    expect(u.rules[1]!.effect).toBe("allow");
    expect(d.rules[1]!.effect).toBe("deny");
  });
  it("simple conditions round-trip and complex ones are refused, not rewritten", () => {
    const s = { pathPrefixes: ["/public"], tables: ["customers"], labels: ["pii"] };
    expect(simpleOf(conditionOf(s))).toEqual(s);
    expect(simpleOf({ any: [{ label_in: { labels: ["x"] } }] })).toBeNull();
    expect(simpleOf({ all: [{ arg_le: { arg: "limit", value: 3 } }] })).toBeNull();
    expect(simpleOf(undefined)).toEqual({ pathPrefixes: [], tables: [], labels: [] });
  });
  it("parseDoc reports invalid JSON and missing rules without throwing", () => {
    expect("error" in parseDoc("{")).toBe(true);
    expect("error" in parseDoc("[]")).toBe(true);
    expect("error" in parseDoc('{"schema":1}')).toBe(true);
    expect("doc" in parseDoc('{"schema":1,"name":"p","rules":[]}')).toBe(true);
  });
});

import { describe, expect, it } from "vitest";
import { conditionSummary, layoutRules, overlaps, wrap, MAX_W, MIN_W } from "@/lib/composerLayout";
import type { PolicyDoc, Rule } from "@/lib/policyGraph";

const rule = (i: number, over: Partial<Rule> = {}): Rule => ({ id: `R${i}`, effect: i % 3 === 0 ? "deny" : i % 3 === 1 ? "allow" : "require_approval", tools: ["filesystem__read_file"], ...over });
const doc = (rules: Rule[]): PolicyDoc => ({ schema: 1, name: "p", rules });

function noOverlap(l: ReturnType<typeof layoutRules>) {
  for (let a = 0; a < l.nodes.length; a++) for (let b = a + 1; b < l.nodes.length; b++) expect(overlaps(l.nodes[a]!, l.nodes[b]!), `${l.nodes[a]!.id} vs ${l.nodes[b]!.id}`).toBe(false);
}

describe("composer layout", () => {
  it("handles an empty rule set", () => {
    const l = layoutRules(doc([]));
    expect(l.nodes).toHaveLength(1);
    expect(l.edges).toHaveLength(0);
  });

  it("lays out a single rule connected to the policy", () => {
    const l = layoutRules(doc([rule(1)]));
    expect(l.nodes.map((n) => n.id)).toEqual(["policy", "rule:0:R1"]);
    expect(l.edges).toEqual([{ id: "e:policy->rule:0:R1", source: "policy", target: "rule:0:R1", label: "first" }]);
    noOverlap(l);
  });

  it("preserves evaluation order top to bottom and chains rules", () => {
    const l = layoutRules(doc([rule(1), rule(2), rule(3), rule(4)]));
    const rules = l.nodes.filter((n) => n.kind === "rule");
    expect(rules.map((n) => n.index)).toEqual([0, 1, 2, 3]);
    for (let i = 1; i < rules.length; i++) expect(rules[i]!.y).toBeGreaterThan(rules[i - 1]!.y + rules[i - 1]!.h);
    expect(l.edges).toHaveLength(4);
    noOverlap(l);
  });

  it("does not overlap with 25 rules and is deterministic", () => {
    const rules = Array.from({ length: 25 }, (_, i) => rule(i + 1));
    const a = layoutRules(doc(rules));
    noOverlap(a);
    expect(layoutRules(doc(rules))).toEqual(a);
    expect(a.nodes).toHaveLength(26);
  });

  it("sizes nodes to long names and multi-condition rules without overlap", () => {
    const long = rule(1, {
      id: "R-very-long-identifier-that-keeps-going-and-going",
      tools: Array.from({ length: 12 }, (_, i) => `some_upstream__very_long_tool_name_${i}`),
      when: { all: [{ path_under: { arg: "path", prefixes: ["/a/b/c/d/e/f/g"] } }, { table_in: { tables: ["customers", "orders"] } }, { label_in: { labels: ["pii", "secret"] } }] },
    });
    const l = layoutRules(doc([long, rule(2), rule(3, { tools: [] })]));
    noOverlap(l);
    for (const n of l.nodes) {
      expect(n.w).toBeGreaterThanOrEqual(MIN_W);
      expect(n.w).toBeLessThanOrEqual(MAX_W);
    }
    expect(l.nodes[1]!.truncated).toBe(true);
    expect(l.nodes[3]!.lines.join(" ")).toContain("(no tools)");
  });

  it("wraps and truncates text, hard-splitting unbroken tokens", () => {
    const w = wrap("x".repeat(200), 200, 3);
    expect(w.lines).toHaveLength(3);
    expect(w.truncated).toBe(true);
    expect(wrap("a, b, c", 400, 3)).toEqual({ lines: ["a, b, c"], truncated: false });
  });

  it("summarizes conditions", () => {
    expect(conditionSummary(undefined)).toBe("always");
    expect(conditionSummary({ all: [] })).toBe("always");
    expect(conditionSummary({ all: [{ label_in: { labels: ["x".repeat(200)] } }] }).length).toBeLessThanOrEqual(90);
  });

  it("tolerates an unexpected document shape", () => {
    expect(() => layoutRules({ schema: 1, name: "x", rules: [{ id: "R", effect: "allow", tools: undefined as unknown as string[] }] })).not.toThrow();
  });
});

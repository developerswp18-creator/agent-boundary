import { describe, expect, it } from "vitest";
import { describeOutcomes, dominantOutcome, filterTopology, layoutEdges, NO_FILTERS, relationshipRows, type Topo } from "@/lib/topology";

const T: Topo = {
  nodes: [
    { id: "upstream:fs", kind: "upstream", label: "fs" },
    { id: "upstream:pg", kind: "upstream", label: "pg" },
    { id: "tool:fs__read", kind: "tool", label: "fs__read", upstream: "fs", registered: true },
    { id: "tool:pg__sel", kind: "tool", label: "pg__sel", upstream: "pg", registered: true },
    { id: "agent:bot", kind: "agent", label: "bot" },
    { id: "agent:bot2", kind: "agent", label: "bot2" },
    { id: "task:t1", kind: "task", label: "bot", task_id: "t1", short_id: "t1", agent: "bot", active: true, state: "active" },
    { id: "task:t2", kind: "task", label: "bot", task_id: "t2", short_id: "t2", agent: "bot", active: false, state: "revoked" },
    { id: "task:t3", kind: "task", label: "bot2", task_id: "t3", short_id: "t3", agent: "bot2", active: true, state: "active" },
    { id: "requested:ghost", kind: "requested_tool", label: "ghost", registered: false },
    { id: "upstream:lonely", kind: "upstream", label: "lonely" },
  ],
  edges: [
    { source: "upstream:fs", target: "tool:fs__read", kind: "exposes" },
    { source: "upstream:pg", target: "tool:pg__sel", kind: "exposes" },
    { source: "agent:bot", target: "task:t1", kind: "issued" },
    { source: "agent:bot", target: "task:t2", kind: "issued" },
    { source: "agent:bot2", target: "task:t3", kind: "issued" },
    { source: "task:t1", target: "tool:fs__read", kind: "calls", outcomes: { delivered: 3, denied: 1 }, count: 4 },
    { source: "task:t2", target: "tool:pg__sel", kind: "calls", outcomes: { held: 2 }, count: 2 },
    { source: "task:t3", target: "requested:ghost", kind: "calls", outcomes: { denied: 1 }, count: 1 },
  ],
};
const ids = (t: Topo) => t.nodes.map((n) => n.id).sort();

describe("topology filters", () => {
  it("returns everything, including disconnected nodes, with no filter", () => {
    expect(filterTopology(T, NO_FILTERS)).toBe(T);
  });
  it("filters by task and keeps its agent and tools", () => {
    const f = filterTopology(T, { ...NO_FILTERS, task: "t1" });
    expect(ids(f)).toEqual(["agent:bot", "task:t1", "tool:fs__read", "upstream:fs"]);
  });
  it("two tasks of the same agent name stay distinct", () => {
    const f = filterTopology(T, { ...NO_FILTERS, agent: "bot" });
    expect(f.nodes.filter((n) => n.kind === "task").map((n) => n.task_id).sort()).toEqual(["t1", "t2"]);
  });
  it("filters by upstream and drops requested tools", () => {
    const f = filterTopology(T, { ...NO_FILTERS, upstream: "pg" });
    expect(ids(f)).toEqual(["agent:bot", "task:t2", "tool:pg__sel", "upstream:pg"]);
  });
  it("filters by outcome and narrows the edge to that outcome", () => {
    const f = filterTopology(T, { ...NO_FILTERS, outcome: "denied" });
    const calls = f.edges.filter((e) => e.kind === "calls");
    expect(calls.map((e) => [e.target, e.count])).toEqual([["tool:fs__read", 1], ["requested:ghost", 1]]);
    expect(ids(f)).toContain("requested:ghost");
    expect(ids(f)).not.toContain("task:t2");
  });
  it("a filter that matches nothing yields an empty graph", () => {
    const f = filterTopology(T, { ...NO_FILTERS, task: "nope" });
    expect(f.nodes).toEqual([]);
    expect(relationshipRows(f)).toEqual([]);
  });
  it("table rows equal the graph edges for the same filter", () => {
    const f = filterTopology(T, { ...NO_FILTERS, agent: "bot2" });
    expect(relationshipRows(f).map((r) => [r.from, r.to])).toEqual(f.edges.map((e) => [e.source, e.target]));
  });
});

describe("outcomes and layout input", () => {
  it("picks the most restrictive outcome", () => {
    expect(dominantOutcome({ delivered: 5, denied: 1 })).toBe("denied");
    expect(dominantOutcome({ delivered: 5 })).toBe("delivered");
    expect(dominantOutcome({ held: 1, delivered: 2 })).toBe("held");
    expect(dominantOutcome(undefined)).toBe("none");
  });
  it("describes outcome counts stably", () => {
    expect(describeOutcomes({ denied: 1, delivered: 3, held: 0 })).toBe("delivered 3, denied 1");
  });
  it("reverses exposes edges so layers read agent, task, tool, upstream", () => {
    const l = layoutEdges(T);
    expect(l[0]).toMatchObject({ source: "tool:fs__read", target: "upstream:fs" });
    expect(l[5]).toMatchObject({ source: "task:t1", target: "tool:fs__read" });
  });
});

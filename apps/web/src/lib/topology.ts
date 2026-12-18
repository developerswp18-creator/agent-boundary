/** Topology model: filtering, outcome classes and table rows. Pure, shared by graph and table. */

export type TNode = {
  id: string;
  kind: "upstream" | "tool" | "agent" | "task" | "requested_tool";
  label: string;
  registered?: boolean;
  status?: string;
  upstream?: string;
  task_id?: string;
  short_id?: string;
  state?: string;
  active?: boolean;
  agent?: string;
  created_at?: string;
  expires_at?: string;
  budget?: number;
  calls_used?: number;
};
export type TEdge = { source: string; target: string; kind: "exposes" | "issued" | "calls"; outcomes?: Record<string, number>; count?: number };
export type Topo = { nodes: TNode[]; edges: TEdge[]; truncated?: boolean; tasks_shown?: number; tasks_total?: number; task_limit?: number };

export const OUTCOMES = ["delivered", "denied", "held", "withheld", "failed", "in_progress"] as const;
export type Outcome = (typeof OUTCOMES)[number];

export type Filters = { task: string; agent: string; upstream: string; outcome: "" | Outcome };
export const NO_FILTERS: Filters = { task: "", agent: "", upstream: "", outcome: "" };
export const hasFilters = (f: Filters): boolean => Boolean(f.task || f.agent || f.upstream || f.outcome);

/** The outcome that decides how a call edge is drawn: the most restrictive one present. */
export function dominantOutcome(outcomes: Record<string, number> | undefined): Outcome | "none" {
  if (!outcomes) return "none";
  for (const o of ["denied", "failed", "held", "withheld", "in_progress", "delivered"] as const) if ((outcomes[o] ?? 0) > 0) return o;
  return "none";
}

export function describeOutcomes(outcomes: Record<string, number> | undefined): string {
  if (!outcomes) return "";
  return Object.entries(outcomes).filter(([, n]) => n > 0).sort(([a], [b]) => a.localeCompare(b)).map(([k, n]) => `${k.replace("_", " ")} ${n}`).join(", ");
}

export function filterTopology(t: Topo, f: Filters): Topo {
  if (!hasFilters(f)) return t;
  const byId = new Map(t.nodes.map((n) => [n.id, n]));
  const toolUpstream = (id: string): string | undefined => byId.get(id)?.upstream;
  const taskOk = (n: TNode | undefined): boolean => !!n && n.kind === "task" && (!f.task || n.task_id === f.task) && (!f.agent || n.agent === f.agent);

  const calls: TEdge[] = [];
  for (const e of t.edges) {
    if (e.kind !== "calls") continue;
    if (!taskOk(byId.get(e.source))) continue;
    const target = byId.get(e.target);
    if (f.upstream && !(target?.kind === "tool" && toolUpstream(e.target) === f.upstream)) continue;
    let outcomes = e.outcomes;
    if (f.outcome) {
      const n = e.outcomes?.[f.outcome] ?? 0;
      if (n === 0) continue;
      outcomes = { [f.outcome]: n };
    }
    calls.push({ ...e, outcomes, count: outcomes ? Object.values(outcomes).reduce((a, b) => a + b, 0) : e.count });
  }

  const keep = new Set<string>();
  const taskDriven = Boolean(f.task || f.agent);
  for (const e of calls) { keep.add(e.source); keep.add(e.target); }
  if (taskDriven && !f.outcome && !f.upstream) for (const n of t.nodes) if (taskOk(n)) keep.add(n.id);
  const issued = t.edges.filter((e) => e.kind === "issued" && keep.has(e.target));
  for (const e of issued) keep.add(e.source);
  const exposes = t.edges.filter((e) => e.kind === "exposes" && keep.has(e.target));
  for (const e of exposes) keep.add(e.source);
  return { ...t, nodes: t.nodes.filter((n) => keep.has(n.id)), edges: [...issued, ...exposes, ...calls] };
}

export type Row = { key: string; from: string; to: string; kind: string; outcome: string };
export function relationshipRows(t: Topo): Row[] {
  return t.edges.map((e, i) => ({ key: `${i}:${e.source}>${e.target}`, from: e.source, to: e.target, kind: e.kind, outcome: describeOutcomes(e.outcomes) }));
}

/** Node box for layout, from its text. Deterministic; no DOM. */
export function nodeSize(n: TNode): { w: number; h: number } {
  const len = Math.max(n.label.length, (n.short_id ?? "").length + 8);
  return { w: Math.min(260, Math.max(130, len * 7 + 28)), h: 48 };
}

export function nodeSubtitle(n: TNode): string {
  switch (n.kind) {
    case "task": return `task ${n.short_id ?? ""} · ${n.active ? "active" : `ended (${n.state})`}`;
    case "tool": return `tool · ${n.status ?? "registered"}`;
    case "requested_tool": return "requested, not registered";
    case "upstream": return "upstream";
    default: return "agent";
  }
}

/** Layout edges: `exposes` is reversed so layers read agent, task, tool, upstream. */
export function layoutEdges(t: Topo): { id: string; source: string; target: string }[] {
  return t.edges.map((e, i) => (e.kind === "exposes" ? { id: `l${i}`, source: e.target, target: e.source } : { id: `l${i}`, source: e.source, target: e.target }));
}

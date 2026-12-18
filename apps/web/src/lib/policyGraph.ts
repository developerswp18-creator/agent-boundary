/**
 * Visual composer model (PS-06). The graph is a projection of the policy document, so the
 * exported JSON is always the document the backend validates, and loading it back
 * reproduces the same graph. Everything the composer does not understand is preserved
 * verbatim, never dropped or rewritten.
 */

export type Effect = "allow" | "deny" | "require_approval";
export type Condition = Record<string, unknown>;
export type Rule = {
  id: string;
  effect: Effect;
  tools: string[];
  description?: string;
  phase?: "pre" | "post";
  when?: Condition;
  [extra: string]: unknown;
};
export type PolicyDoc = { schema: number; name: string; rules: Rule[]; [extra: string]: unknown };

export type GraphNode =
  | { id: "policy"; kind: "policy"; meta: Record<string, unknown> }
  | { id: string; kind: "rule"; rule: Rule };
export type Graph = { nodes: GraphNode[]; edges: { source: string; target: string }[] };

export function documentToGraph(doc: PolicyDoc): Graph {
  const { rules, ...meta } = doc;
  const nodes: GraphNode[] = [{ id: "policy", kind: "policy", meta }];
  const edges: Graph["edges"] = [];
  rules.forEach((rule, i) => {
    const id = `rule:${i}:${rule.id}`;
    nodes.push({ id, kind: "rule", rule: structuredClone(rule) });
    edges.push({ source: "policy", target: id });
  });
  return { nodes, edges };
}

export function graphToDocument(graph: Graph): PolicyDoc {
  const policy = graph.nodes.find((n) => n.kind === "policy");
  if (!policy || policy.kind !== "policy") throw new Error("graph has no policy node");
  const byId = new Map(graph.nodes.map((n) => [n.id, n]));
  const rules: Rule[] = [];
  for (const e of graph.edges.filter((x) => x.source === "policy")) {
    const n = byId.get(e.target);
    if (n && n.kind === "rule") rules.push(structuredClone(n.rule));
  }
  return { ...structuredClone(policy.meta), rules } as PolicyDoc;
}

/** Simple-condition view: a flat conjunction of path_under, table_in and label_in leaves. */
export type Simple = { pathPrefixes: string[]; tables: string[]; labels: string[] };

export function simpleOf(when: Condition | undefined): Simple | null {
  if (when === undefined) return { pathPrefixes: [], tables: [], labels: [] };
  const all = when["all"];
  if (Object.keys(when).length !== 1 || !Array.isArray(all)) return null;
  const out: Simple = { pathPrefixes: [], tables: [], labels: [] };
  for (const leaf of all as Condition[]) {
    const keys = Object.keys(leaf);
    if (keys.length !== 1) return null;
    const [k] = keys as [string];
    const body = leaf[k] as Record<string, unknown>;
    if (k === "path_under" && body["arg"] === "path" && Array.isArray(body["prefixes"])) out.pathPrefixes.push(...(body["prefixes"] as string[]));
    else if (k === "table_in" && Array.isArray(body["tables"])) out.tables.push(...(body["tables"] as string[]));
    else if (k === "label_in" && Array.isArray(body["labels"])) out.labels.push(...(body["labels"] as string[]));
    else return null;
  }
  return out;
}

export function conditionOf(s: Simple): Condition {
  const all: Condition[] = [];
  if (s.pathPrefixes.length) all.push({ path_under: { arg: "path", prefixes: s.pathPrefixes } });
  if (s.tables.length) all.push({ table_in: { tables: s.tables } });
  if (s.labels.length) all.push({ label_in: { labels: s.labels } });
  return { all };
}

export function addRule(doc: PolicyDoc, effect: Effect = "deny"): PolicyDoc {
  let n = doc.rules.length + 1;
  const ids = new Set(doc.rules.map((r) => r.id));
  while (ids.has(`R${n}`)) n += 1;
  return { ...doc, rules: [...doc.rules, { id: `R${n}`, effect, tools: ["*"], when: { all: [] } }] };
}

export function updateRule(doc: PolicyDoc, index: number, patch: Partial<Rule>): PolicyDoc {
  return { ...doc, rules: doc.rules.map((r, i) => (i === index ? { ...r, ...patch } : r)) };
}

export function removeRule(doc: PolicyDoc, index: number): PolicyDoc {
  return { ...doc, rules: doc.rules.filter((_, i) => i !== index) };
}

export function parseDoc(text: string): { doc: PolicyDoc } | { error: string } {
  try {
    const v = JSON.parse(text) as unknown;
    if (typeof v !== "object" || v === null || Array.isArray(v)) return { error: "The document must be a JSON object." };
    const o = v as Record<string, unknown>;
    if (!Array.isArray(o["rules"])) return { error: 'The document needs a "rules" list.' };
    return { doc: o as PolicyDoc };
  } catch (e) {
    return { error: e instanceof Error ? e.message : "Invalid JSON." };
  }
}

"use client";

import "@xyflow/react/dist/style.css";
import { Background, Controls, ReactFlow, type Edge, type Node } from "@xyflow/react";
import ELK from "elkjs/lib/elk.bundled.js";
import { useEffect, useMemo, useState } from "react";
import {
  addRule, conditionOf, documentToGraph, parseDoc, removeRule, simpleOf, updateRule,
  type Effect, type PolicyDoc, type Rule,
} from "@/lib/policyGraph";

const EFFECT_COLOR: Record<Effect, string> = { allow: "#5ef2ff", deny: "#ff5d7a", require_approval: "#ffc15e" };
const split = (s: string) => s.split(",").map((x) => x.trim()).filter(Boolean);

/**
 * Graph view plus accessible form editing of the same document (PS-06). The JSON text is the
 * single source of truth: every edit rewrites it, and the graph is derived from it.
 */
export function PolicyComposer({ text, onChange }: { text: string; onChange: (next: string) => void }) {
  const parsed = useMemo(() => parseDoc(text), [text]);
  const [selected, setSelected] = useState(0);
  const [laid, setLaid] = useState<{ nodes: Node[]; edges: Edge[] } | null>(null);
  const doc = "doc" in parsed ? parsed.doc : null;

  useEffect(() => {
    if (!doc) return;
    let cancelled = false;
    const g = documentToGraph(doc);
    void new ELK()
      .layout({
        id: "root",
        layoutOptions: { "elk.algorithm": "layered", "elk.direction": "RIGHT", "elk.spacing.nodeNode": "18" },
        children: g.nodes.map((n) => ({ id: n.id, width: n.kind === "policy" ? 150 : 230, height: 46 })),
        edges: g.edges.map((e, i) => ({ id: `e${i}`, sources: [e.source], targets: [e.target] })),
      })
      .then((res) => {
        if (cancelled) return;
        const pos = new Map((res.children ?? []).map((c) => [c.id, { x: c.x ?? 0, y: c.y ?? 0 }]));
        setLaid({
          nodes: g.nodes.map((n, i) => ({
            id: n.id, position: pos.get(n.id) ?? { x: 0, y: 0 },
            data: { label: n.kind === "policy" ? `Policy: ${String(n.meta["name"] ?? "")}` : `${n.rule.id}: ${n.rule.effect} ${n.rule.tools.join(", ")}` },
            style: {
              background: "#0c1118", color: "#e8eef6", fontSize: 12, borderRadius: 8, width: n.kind === "policy" ? 150 : 230,
              border: `2px solid ${n.kind === "policy" ? "#93a2b5" : EFFECT_COLOR[n.rule.effect] ?? "#243040"}`,
              outline: n.kind === "rule" && i - 1 === selected ? "2px solid #fff" : "none",
            },
          })),
          edges: g.edges.map((e, i) => ({ id: `e${i}`, source: e.source, target: e.target, style: { stroke: "#243040" } })),
        });
      });
    return () => { cancelled = true; };
  }, [doc, selected]);

  if (!doc) return <p className="err" role="alert">The composer needs valid JSON: {"error" in parsed ? parsed.error : ""}</p>;
  const emit = (d: PolicyDoc) => onChange(JSON.stringify(d, null, 2));
  const idx = Math.min(selected, doc.rules.length - 1);
  const rule: Rule | undefined = doc.rules[idx];
  const simple = rule ? simpleOf(rule.when) : null;

  return (
    <section aria-label="Visual policy composer">
      <div className="flow" style={{ height: "18rem" }} role="img" aria-label={`Graph of a policy with ${doc.rules.length} rules. The rule list below is the keyboard and screen reader alternative.`}>
        {laid && <ReactFlow nodes={laid.nodes} edges={laid.edges} fitView nodesDraggable={false}
          onNodeClick={(_, n) => { const m = /^rule:(\d+):/.exec(n.id); if (m) setSelected(Number(m[1])); }}
          proOptions={{ hideAttribution: true }}><Background color="#243040" /><Controls showInteractive={false} /></ReactFlow>}
      </div>
      <div className="row" style={{ margin: "0.6rem 0" }}>
        <button onClick={() => { emit(addRule(doc)); setSelected(doc.rules.length); }}>Add rule</button>
        <button className="danger" disabled={!rule} onClick={() => { emit(removeRule(doc, idx)); setSelected(Math.max(0, idx - 1)); }}>Remove selected rule</button>
      </div>
      <ul aria-label="Rules" style={{ listStyle: "none", padding: 0, display: "grid", gap: "0.3rem" }}>
        {doc.rules.map((r, i) => (
          <li key={`${i}-${r.id}`}>
            <button aria-pressed={i === idx} onClick={() => setSelected(i)}>{r.id}: {r.effect} on {r.tools.join(", ")}</button>
          </li>
        ))}
      </ul>
      {rule && (
        <div className="card" aria-label={`Edit rule ${rule.id}`}>
          <label htmlFor="rule-id">Rule id</label>
          <input id="rule-id" value={rule.id} onChange={(e) => emit(updateRule(doc, idx, { id: e.target.value }))} />
          <label htmlFor="rule-effect">Effect</label>
          <select id="rule-effect" value={rule.effect} onChange={(e) => emit(updateRule(doc, idx, { effect: e.target.value as Effect }))}>
            <option value="allow">allow</option><option value="deny">deny</option><option value="require_approval">require_approval</option>
          </select>
          <label htmlFor="rule-tools">Tools (comma separated, * for all)</label>
          <input id="rule-tools" value={rule.tools.join(", ")} onChange={(e) => emit(updateRule(doc, idx, { tools: split(e.target.value) }))} />
          <label htmlFor="rule-phase">Phase</label>
          <select id="rule-phase" value={rule.phase ?? "pre"} onChange={(e) => emit(updateRule(doc, idx, { phase: e.target.value as "pre" | "post" }))}>
            <option value="pre">pre (before execution)</option><option value="post">post (after execution)</option>
          </select>
          {simple ? (
            <>
              <label htmlFor="rule-paths">Path prefixes (comma separated)</label>
              <input id="rule-paths" value={simple.pathPrefixes.join(", ")} onChange={(e) => emit(updateRule(doc, idx, { when: conditionOf({ ...simple, pathPrefixes: split(e.target.value) }) }))} />
              <label htmlFor="rule-tables">Tables (comma separated)</label>
              <input id="rule-tables" value={simple.tables.join(", ")} onChange={(e) => emit(updateRule(doc, idx, { when: conditionOf({ ...simple, tables: split(e.target.value) }) }))} />
              <label htmlFor="rule-labels">Data labels (comma separated)</label>
              <input id="rule-labels" value={simple.labels.join(", ")} onChange={(e) => emit(updateRule(doc, idx, { when: conditionOf({ ...simple, labels: split(e.target.value) }) }))} />
            </>
          ) : (
            <p className="muted">This rule uses conditions the form does not model. They are preserved exactly; edit them in the JSON editor.</p>
          )}
        </div>
      )}
    </section>
  );
}

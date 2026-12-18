"use client";

import "@xyflow/react/dist/style.css";
import { Background, Handle, MarkerType, Position, ReactFlow, ReactFlowProvider, useReactFlow, type Edge, type Node, type NodeProps } from "@xyflow/react";
import { useEffect, useMemo, useState } from "react";
import { effectLabel, layoutRules, type NodeBox } from "@/lib/composerLayout";
import {
  addRule, conditionOf, parseDoc, removeRule, simpleOf, updateRule,
  type Effect, type PolicyDoc, type Rule,
} from "@/lib/policyGraph";

const EFFECT_COLOR: Record<Effect, string> = { allow: "#5ef2ff", deny: "#ff5d7a", require_approval: "#ffc15e" };
const EFFECT_MARK: Record<Effect, string> = { allow: "✓", deny: "✕", require_approval: "?" };
const split = (s: string) => s.split(",").map((x) => x.trim()).filter(Boolean);

type NodeData = { box: NodeBox; selected: boolean; [k: string]: unknown };

/** One node. Effect is shown by text and a mark as well as by color. */
function BoxNode({ data }: NodeProps<Node<NodeData>>) {
  const { box, selected } = data;
  const color = box.kind === "policy" ? "#93a2b5" : EFFECT_COLOR[box.effect ?? "deny"] ?? "#93a2b5";
  return (
    <div
      className="cnode"
      data-testid={box.kind === "rule" ? `rule-node-${box.index}` : "policy-node"}
      data-selected={selected ? "true" : undefined}
      style={{ width: box.w, height: box.h, borderColor: color, boxShadow: selected ? `0 0 0 3px #fff, 0 0 0 5px ${color}` : "none" }}
      title={box.lines.join("\n")}
    >
      <Handle type="target" position={Position.Top} isConnectable={false} />
      {box.lines.map((ln, n) => (
        <div key={n} className={n === 0 ? "cnode-h" : "cnode-l"}>
          {n === 0 && box.kind === "rule" && box.effect && <span aria-hidden="true" style={{ color }}>{EFFECT_MARK[box.effect]} </span>}
          {ln}
        </div>
      ))}
      <Handle type="source" position={Position.Bottom} isConnectable={false} />
    </div>
  );
}
const nodeTypes = { box: BoxNode };

function Toolbar() {
  const rf = useReactFlow();
  return (
    <div className="flow-tools" role="toolbar" aria-label="Graph view controls">
      <button type="button" aria-label="Zoom in" onClick={() => void rf.zoomIn({ duration: 150 })}>＋ Zoom in</button>
      <button type="button" aria-label="Zoom out" onClick={() => void rf.zoomOut({ duration: 150 })}>－ Zoom out</button>
      <button type="button" aria-label="Fit graph to view" onClick={() => void rf.fitView({ padding: 0.15, minZoom: 0.05, duration: 150 })}>Fit</button>
      <button type="button" aria-label="Reset zoom to 100%" onClick={() => void rf.setViewport({ x: 20, y: 20, zoom: 1 }, { duration: 150 })}>100%</button>
    </div>
  );
}

/**
 * Graph view plus accessible form editing of the same document (PS-06). The JSON text is the
 * single source of truth: every edit rewrites it, and the graph is derived from it. Layout is
 * deterministic and measured (see lib/composerLayout.ts); the rule list is the non-graph
 * alternative and drives selection for keyboard and screen reader users.
 */
export function PolicyComposer({ text, onChange }: { text: string; onChange: (next: string) => void }) {
  return (
    <ReactFlowProvider>
      <Inner text={text} onChange={onChange} />
    </ReactFlowProvider>
  );
}

function Inner({ text, onChange }: { text: string; onChange: (next: string) => void }) {
  const parsed = useMemo(() => parseDoc(text), [text]);
  const [selected, setSelected] = useState(0);
  const doc = "doc" in parsed ? parsed.doc : null;
  const layout = useMemo(() => (doc ? layoutRules(doc) : null), [doc]);
  const rf = useReactFlow();

  const graph = useMemo(() => {
    if (!layout) return null;
    const nodes: Node<NodeData>[] = layout.nodes.map((b) => ({
      id: b.id, type: "box", position: { x: b.x, y: b.y }, width: b.w, height: b.h, draggable: false,
      data: { box: b, selected: b.kind === "rule" && b.index === selected },
      ariaLabel: b.kind === "rule" ? `Rule ${b.index + 1} of ${layout.nodes.length - 1}: ${b.title}, ${b.effect ? effectLabel(b.effect) : ""}` : b.lines[0],
    }));
    const edges: Edge[] = layout.edges.map((e) => ({
      id: e.id, source: e.source, target: e.target, label: e.label, type: "smoothstep",
      markerEnd: { type: MarkerType.ArrowClosed, color: "#93a2b5", width: 18, height: 18 },
      style: { stroke: "#93a2b5", strokeWidth: 2 },
      labelStyle: { fill: "#e8eef6", fontSize: 11 }, labelBgStyle: { fill: "#0c1118" }, labelBgPadding: [4, 2] as [number, number],
    }));
    return { nodes, edges };
  }, [layout, selected]);

  const count = layout?.nodes.length ?? 0;
  useEffect(() => {
    const t = setTimeout(() => { void rf.fitView({ padding: 0.15, minZoom: 0.5, maxZoom: 1 }); }, 50);
    return () => clearTimeout(t);
  }, [count, rf]);

  if (!doc) return <p className="err" role="alert">The composer needs valid JSON: {"error" in parsed ? parsed.error : ""}</p>;
  const emit = (d: PolicyDoc) => onChange(JSON.stringify(d, null, 2));
  const idx = Math.min(selected, doc.rules.length - 1);
  const rule: Rule | undefined = doc.rules[idx];
  const simple = rule ? simpleOf(rule.when) : null;

  return (
    <section aria-label="Visual policy composer">
      <div className="flow composer-flow" role="group" aria-label={`Graph of a policy with ${doc.rules.length} rules, in evaluation order. The rule list below is the keyboard and screen reader alternative.`}>
        {graph && (
          <ReactFlow nodes={graph.nodes} edges={graph.edges} nodeTypes={nodeTypes} fitView fitViewOptions={{ padding: 0.15, minZoom: 0.5, maxZoom: 1 }} minZoom={0.1} maxZoom={2}
            nodesDraggable={false} nodesConnectable={false} elementsSelectable
            onNodeClick={(_, n) => { const m = /^rule:(\d+):/.exec(n.id); if (m) setSelected(Number(m[1])); }}
            onSelectionChange={({ nodes }) => { const m = nodes[0] ? /^rule:(\d+):/.exec(nodes[0].id) : null; if (m) setSelected(Number(m[1])); }}
            proOptions={{ hideAttribution: true }}>
            <Background color="#243040" />
          </ReactFlow>
        )}
        <Toolbar />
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
            <>
              <p className="muted">This rule uses conditions the form does not model. They are preserved exactly; edit them in the JSON editor.</p>
              <pre aria-label={`Conditions of rule ${rule.id}`}>{JSON.stringify(rule.when, null, 2)}</pre>
            </>
          )}
        </div>
      )}
    </section>
  );
}

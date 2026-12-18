"use client";

import "@xyflow/react/dist/style.css";
import { Background, Handle, MarkerType, Position, ReactFlow, ReactFlowProvider, useReactFlow, type Edge, type Node, type NodeProps } from "@xyflow/react";
import { useEffect, useMemo, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { layoutGraph } from "@/lib/elkLayout";
import {
  describeOutcomes, dominantOutcome, filterTopology, hasFilters, layoutEdges, nodeSize, nodeSubtitle, NO_FILTERS, OUTCOMES, relationshipRows,
  type Filters, type Outcome, type TEdge, type TNode, type Topo,
} from "@/lib/topology";
import { Empty, ErrorBox, Loading } from "@/components/ui";

const KIND_COLOR: Record<TNode["kind"], string> = { upstream: "#93a2b5", tool: "#5ef2ff", agent: "#c58bff", task: "#ffc15e", requested_tool: "#ff5d7a" };
const KIND_MARK: Record<TNode["kind"], string> = { upstream: "U", tool: "T", agent: "A", task: "K", requested_tool: "!" };
const OUTCOME_STYLE: Record<Outcome | "none", { color: string; dash?: string; label: string }> = {
  delivered: { color: "#5ef2ff", label: "Delivered" },
  denied: { color: "#ff5d7a", dash: "8 5", label: "Denied" },
  held: { color: "#ffc15e", dash: "2 5", label: "Held for approval" },
  withheld: { color: "#c58bff", dash: "10 3 2 3", label: "Result withheld" },
  failed: { color: "#ff8a5d", dash: "3 3", label: "Failed or timed out" },
  in_progress: { color: "#93a2b5", dash: "1 4", label: "In progress" },
  none: { color: "#93a2b5", label: "Relationship" },
};

type Data = { node: TNode; w: number; h: number; selected: boolean; [k: string]: unknown };

function TNodeView({ data }: NodeProps<Node<Data>>) {
  const { node: n, w, h, selected } = data;
  const color = KIND_COLOR[n.kind];
  const historical = n.kind === "task" && !n.active;
  return (
    <div className="cnode" data-testid={`topo-node-${n.id}`} style={{ width: w, height: h, borderColor: color, borderStyle: historical || n.kind === "requested_tool" ? "dashed" : "solid", opacity: historical ? 0.8 : 1, boxShadow: selected ? `0 0 0 3px #fff, 0 0 0 5px ${color}` : "none" }} title={`${n.label} (${nodeSubtitle(n)})`}>
      <Handle type="target" position={Position.Left} isConnectable={false} />
      <div className="cnode-h"><span aria-hidden="true" style={{ color }}>{KIND_MARK[n.kind]} </span>{n.label}</div>
      <div className="cnode-l">{nodeSubtitle(n)}</div>
      <Handle type="source" position={Position.Right} isConnectable={false} />
    </div>
  );
}
const nodeTypes = { t: TNodeView };

function Tools({ version }: { version: number }) {
  const rf = useReactFlow();
  useEffect(() => { const t = setTimeout(() => { void rf.fitView({ padding: 0.12 }); }, 50); return () => clearTimeout(t); }, [version, rf]);
  return (
    <div className="flow-tools" role="toolbar" aria-label="Graph view controls">
      <button type="button" aria-label="Zoom in" onClick={() => void rf.zoomIn({ duration: 150 })}>＋ Zoom in</button>
      <button type="button" aria-label="Zoom out" onClick={() => void rf.zoomOut({ duration: 150 })}>－ Zoom out</button>
      <button type="button" aria-label="Fit graph to view" onClick={() => void rf.fitView({ padding: 0.12, duration: 150 })}>Fit</button>
      <button type="button" aria-label="Reset view" onClick={() => void rf.setViewport({ x: 20, y: 20, zoom: 1 }, { duration: 150 })}>Reset</button>
    </div>
  );
}

export default function TopologyPage() {
  return <ReactFlowProvider><Topology /></ReactFlowProvider>;
}

type Sel = { type: "node"; id: string } | { type: "edge"; index: number } | null;

function Topology() {
  const q = useQuery({ queryKey: ["topology"], queryFn: () => api<Topo>("/v1/topology"), refetchInterval: 5000 });
  const [filters, setFilters] = useState<Filters>(NO_FILTERS);
  const [sel, setSel] = useState<Sel>(null);
  const [laid, setLaid] = useState<{ nodes: Node<Data>[]; edges: Edge[]; engine: string } | null>(null);
  const [layoutError, setLayoutError] = useState(false);
  const seq = useRef(0);
  const [layoutVersion, setLayoutVersion] = useState(0);

  const full = q.data;
  const view = useMemo(() => (full ? filterTopology(full, filters) : null), [full, filters]);
  const selId = sel?.type === "node" ? sel.id : null;

  useEffect(() => {
    if (!view) return;
    const my = ++seq.current;
    const sizes = new Map(view.nodes.map((n) => [n.id, nodeSize(n)]));
    void layoutGraph(view.nodes.map((n) => ({ id: n.id, width: sizes.get(n.id)!.w, height: sizes.get(n.id)!.h })), layoutEdges(view))
      .then(({ positions, engine }) => {
        if (my !== seq.current) return; // a newer layout superseded this one
        setLayoutError(false);
        setLayoutVersion((v) => v + 1);
        setLaid({
          engine,
          nodes: view.nodes.map((n) => ({ id: n.id, type: "t", position: positions.get(n.id) ?? { x: 0, y: 0 }, width: sizes.get(n.id)!.w, height: sizes.get(n.id)!.h, draggable: false, ariaLabel: `${n.kind} ${n.label}, ${nodeSubtitle(n)}`, data: { node: n, w: sizes.get(n.id)!.w, h: sizes.get(n.id)!.h, selected: false } })),
          edges: view.edges.map((e, i): Edge => {
            const o = e.kind === "calls" ? dominantOutcome(e.outcomes) : "none";
            const st = OUTCOME_STYLE[o];
            return {
              id: `e${i}`, source: e.source, target: e.target, type: "smoothstep", data: { index: i },
              markerEnd: { type: MarkerType.ArrowClosed, color: st.color, width: 16, height: 16 },
              style: { stroke: st.color, strokeDasharray: st.dash, strokeWidth: e.kind === "calls" ? Math.min(5, 1.5 + Math.log2(1 + (e.count ?? 1))) : 1.25, opacity: e.kind === "calls" ? 1 : 0.6 },
            };
          }),
        });
      })
      .catch(() => { if (my === seq.current) setLayoutError(true); });
  }, [view]);

  const nodes = useMemo(() => laid?.nodes.map((n) => ({ ...n, data: { ...n.data, selected: n.id === selId } })) ?? [], [laid, selId]);

  if (q.isLoading) return <Loading what="topology" />;
  if (q.error || !full || !view) return <ErrorBox error={q.error} retry={() => void q.refetch()} />;

  const tasks = full.nodes.filter((n) => n.kind === "task");
  const agents = [...new Set(tasks.map((n) => n.agent ?? ""))].filter(Boolean).sort();
  const upstreams = full.nodes.filter((n) => n.kind === "upstream").map((n) => n.label).sort();
  const rows = relationshipRows(view);
  const nodeById = new Map(full.nodes.map((n) => [n.id, n]));
  const selNode = sel?.type === "node" ? nodeById.get(sel.id) : undefined;
  const selEdge: TEdge | undefined = sel?.type === "edge" ? view.edges[sel.index] : undefined;
  const set = (patch: Partial<Filters>) => { setFilters((f) => ({ ...f, ...patch })); setSel(null); };

  return (
    <>
      <h1>Topology</h1>
      <p className="muted">Built only from registered upstreams, discovered tools, issued tasks and recorded calls. Call edges are history; a task drawn with a dashed border no longer holds authority.</p>
      {full.truncated && <p role="status" className="muted" data-testid="topo-truncated">Showing the {full.tasks_shown} most recent of {full.tasks_total} tasks.</p>}

      <fieldset className="filters" aria-label="Topology filters">
        <div><label htmlFor="f-task">Task</label>
          <select id="f-task" value={filters.task} onChange={(e) => set({ task: e.target.value })}><option value="">All tasks</option>{tasks.map((t) => <option key={t.id} value={t.task_id}>{t.label} · {t.short_id} ({t.active ? "active" : t.state})</option>)}</select></div>
        <div><label htmlFor="f-agent">Agent</label>
          <select id="f-agent" value={filters.agent} onChange={(e) => set({ agent: e.target.value })}><option value="">All agents</option>{agents.map((a) => <option key={a}>{a}</option>)}</select></div>
        <div><label htmlFor="f-up">Upstream</label>
          <select id="f-up" value={filters.upstream} onChange={(e) => set({ upstream: e.target.value })}><option value="">All upstreams</option>{upstreams.map((a) => <option key={a}>{a}</option>)}</select></div>
        <div><label htmlFor="f-out">Outcome</label>
          <select id="f-out" value={filters.outcome} onChange={(e) => set({ outcome: e.target.value as Filters["outcome"] })}><option value="">All outcomes</option>{OUTCOMES.map((o) => <option key={o} value={o}>{OUTCOME_STYLE[o].label}</option>)}</select></div>
        <div className="filters-actions"><button disabled={!hasFilters(filters)} onClick={() => set(NO_FILTERS)}>Clear filters</button></div>
      </fieldset>

      {full.nodes.length === 0 ? <Empty>Nothing is registered yet. Register an upstream and issue a task to see relationships here.</Empty>
        : view.nodes.length === 0 ? <Empty>No relationships match these filters. <button onClick={() => set(NO_FILTERS)}>Clear filters</button></Empty> : (
        <div className="split">
          <div className="flow topo-flow" role="group" aria-label={`Graph of ${view.nodes.length} nodes and ${view.edges.length} relationships. The same data is listed in the tables below.`}>
            {layoutError ? <p className="err" role="alert" style={{ padding: "1rem" }}>The graph layout failed. The tables below still show every relationship.</p> : !laid ? <p className="muted" role="status" style={{ padding: "1rem" }}>Laying out the graph…</p> : (
              <ReactFlow nodes={nodes} edges={laid.edges} nodeTypes={nodeTypes} fitView fitViewOptions={{ padding: 0.12 }} minZoom={0.1} maxZoom={2} nodesDraggable={false} nodesConnectable={false} proOptions={{ hideAttribution: true }}
                onNodeClick={(_, n) => setSel({ type: "node", id: n.id })} onEdgeClick={(_, e) => setSel({ type: "edge", index: (e.data as { index: number }).index })} onPaneClick={() => setSel(null)}>
                <Background color="#243040" />
              </ReactFlow>
            )}
            <Tools version={layoutVersion} />
          </div>
          <aside className="details" aria-label="Details" aria-live="polite">
            <h2 style={{ marginTop: 0 }}>Details</h2>
            {selNode ? <NodeDetails n={selNode} /> : selEdge ? <EdgeDetails e={selEdge} byId={nodeById} /> : <p className="muted">Select a node or a relationship, in the graph or in the tables below.</p>}
          </aside>
        </div>
      )}

      <Legend />

      <h2>Relationships (text alternative)</h2>
      {rows.length === 0 ? <Empty>No relationships recorded{hasFilters(filters) ? " for these filters" : ""}.</Empty> : (
        <div className="table-wrap"><table aria-label="Relationships"><thead><tr><th>From</th><th>Kind</th><th>To</th><th>Outcome</th><th><span className="sr">Details</span></th></tr></thead>
          <tbody>{rows.map((r, i) => <tr key={r.key}><td className="mono wrap">{r.from}</td><td>{r.kind}</td><td className="mono wrap">{r.to}</td><td>{r.outcome}</td><td><button aria-label={`Show details of ${r.from} to ${r.to}`} onClick={() => setSel({ type: "edge", index: i })}>Details</button></td></tr>)}</tbody></table></div>
      )}
      <h2>Nodes</h2>
      <div className="table-wrap"><table aria-label="Nodes"><thead><tr><th>Kind</th><th>Name</th><th>State</th><th><span className="sr">Details</span></th></tr></thead>
        <tbody>{view.nodes.map((n) => <tr key={n.id}><td>{n.kind.replace("_", " ")}</td><td className="wrap">{n.label}{n.short_id ? <span className="mono"> {n.short_id}</span> : null}</td><td>{nodeSubtitle(n)}</td><td><button aria-label={`Show details of ${n.kind} ${n.label}`} onClick={() => setSel({ type: "node", id: n.id })}>Details</button></td></tr>)}</tbody></table></div>
      {laid && <p className="muted" style={{ fontSize: "0.8rem" }}>Layout engine: {laid.engine === "worker" ? "ELK in a Web Worker" : "ELK on the main thread (worker unavailable)"}.</p>}
    </>
  );
}

function NodeDetails({ n }: { n: TNode }) {
  return (
    <dl className="kv">
      <dt>Kind</dt><dd>{n.kind.replace("_", " ")}</dd>
      <dt>Name</dt><dd className="wrap">{n.label}</dd>
      {n.task_id && <><dt>Task id</dt><dd className="mono wrap">{n.task_id}</dd></>}
      {n.kind === "task" && <><dt>Authority</dt><dd>{n.active ? "Holds authority now" : `Historical (${n.state})`}</dd><dt>Calls used</dt><dd>{n.calls_used} of {n.budget}</dd><dt>Expires</dt><dd className="mono">{n.expires_at}</dd></>}
      {n.kind === "tool" && <><dt>Upstream</dt><dd>{n.upstream}</dd><dt>Status</dt><dd>{n.status}</dd></>}
      {n.kind === "requested_tool" && <><dt>Note</dt><dd>A call asked for this name, but no registered tool has it. It was never executable.</dd></>}
    </dl>
  );
}

function EdgeDetails({ e, byId }: { e: TEdge; byId: Map<string, TNode> }) {
  const name = (id: string) => { const n = byId.get(id); return n ? `${n.label}${n.short_id ? ` (${n.short_id})` : ""}` : id; };
  return (
    <dl className="kv">
      <dt>From</dt><dd className="wrap">{name(e.source)}</dd>
      <dt>To</dt><dd className="wrap">{name(e.target)}</dd>
      <dt>Kind</dt><dd>{e.kind === "calls" ? "calls (recorded history)" : e.kind === "issued" ? "agent issued task" : "upstream exposes tool"}</dd>
      {e.kind === "calls" && <><dt>Calls</dt><dd>{e.count}</dd><dt>Outcomes</dt><dd>{describeOutcomes(e.outcomes)}</dd></>}
    </dl>
  );
}

function Legend() {
  return (
    <section aria-label="Legend" className="legend">
      <h2>Legend</h2>
      <ul>
        {(Object.keys(KIND_COLOR) as TNode["kind"][]).map((k) => <li key={k}><span className="swatch" style={{ borderColor: KIND_COLOR[k] }}><span aria-hidden="true" style={{ color: KIND_COLOR[k] }}>{KIND_MARK[k]}</span></span> {k === "requested_tool" ? "Requested name that is not a registered tool (dashed)" : k === "task" ? "Task (dashed when it no longer holds authority)" : k[0]!.toUpperCase() + k.slice(1)}</li>)}
        {(["delivered", "denied", "held", "withheld", "failed", "in_progress"] as const).map((o) => (
          <li key={o}><svg width="40" height="10" aria-hidden="true"><line x1="0" y1="5" x2="40" y2="5" stroke={OUTCOME_STYLE[o].color} strokeWidth="3" strokeDasharray={OUTCOME_STYLE[o].dash} /></svg> {OUTCOME_STYLE[o].label}</li>
        ))}
      </ul>
      <p className="muted">Where one task made calls with several outcomes to the same tool, the line shows the most restrictive outcome and the details list every count. Line thickness grows with the number of calls.</p>
    </section>
  );
}

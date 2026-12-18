"use client";

import "@xyflow/react/dist/style.css";
import { Background, Controls, ReactFlow, type Edge, type Node } from "@xyflow/react";
import ELK from "elkjs/lib/elk.bundled.js";
import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { Empty, ErrorBox, Loading } from "@/components/ui";

type Topo = {
  nodes: { id: string; kind: string; label: string; status?: string; state?: string }[];
  edges: { source: string; target: string; kind: string; outcome?: string; count?: number }[];
};
const COLORS: Record<string, string> = { upstream: "#93a2b5", tool: "#5ef2ff", task: "#ffc15e" };

export default function Topology() {
  const q = useQuery({ queryKey: ["topology"], queryFn: () => api<Topo>("/v1/topology"), refetchInterval: 5000 });
  const [laid, setLaid] = useState<{ nodes: Node[]; edges: Edge[] } | null>(null);

  useEffect(() => {
    const t = q.data;
    if (!t) return;
    let cancelled = false;
    const elk = new ELK();
    const ids = new Set(t.nodes.map((n) => n.id));
    const edges = t.edges.filter((e) => ids.has(e.source) && ids.has(e.target));
    void elk
      .layout({
        id: "root",
        layoutOptions: { "elk.algorithm": "layered", "elk.direction": "RIGHT", "elk.spacing.nodeNode": "28" },
        children: t.nodes.map((n) => ({ id: n.id, width: 190, height: 40 })),
        edges: edges.map((e, i) => ({ id: `e${i}`, sources: [e.source], targets: [e.target] })),
      })
      .then((g) => {
        if (cancelled) return;
        const pos = new Map((g.children ?? []).map((c) => [c.id, { x: c.x ?? 0, y: c.y ?? 0 }]));
        setLaid({
          nodes: t.nodes.map((n) => ({
            id: n.id,
            position: pos.get(n.id) ?? { x: 0, y: 0 },
            data: { label: `${n.label}${n.status ? ` (${n.status})` : n.state ? ` (${n.state})` : ""}` },
            style: { background: "#0c1118", color: "#e8eef6", border: `1px solid ${COLORS[n.kind] ?? "#243040"}`, borderRadius: 8, fontSize: 12, width: 190 },
          })),
          edges: edges.map((e, i) => ({
            id: `e${i}`, source: e.source, target: e.target,
            label: e.kind === "calls" ? `${e.outcome} ×${e.count}` : undefined,
            style: { stroke: e.outcome === "denied" ? "#ff5d7a" : e.outcome === "held" ? "#ffc15e" : "#5ef2ff" },
            labelStyle: { fill: "#e8eef6", fontSize: 11 }, labelBgStyle: { fill: "#06080c" },
          })),
        });
      });
    return () => { cancelled = true; };
  }, [q.data]);

  if (q.isLoading) return <Loading what="topology" />;
  if (q.error) return <ErrorBox error={q.error} retry={() => void q.refetch()} />;
  const t = q.data!;
  return (
    <>
      <h1>Topology</h1>
      <p className="muted">Built only from registered upstreams, discovered tools, issued tasks and recorded calls.</p>
      {t.nodes.length === 0 ? <Empty>Nothing is registered yet.</Empty> : (
        <div className="flow" role="img" aria-label={`Graph of ${t.nodes.length} nodes and ${t.edges.length} relationships. The same data is listed below.`}>
          {laid && <ReactFlow nodes={laid.nodes} edges={laid.edges} fitView nodesDraggable={false} proOptions={{ hideAttribution: true }}><Background color="#243040" /><Controls showInteractive={false} /></ReactFlow>}
        </div>
      )}
      <h2>Relationships (text alternative)</h2>
      {t.edges.length === 0 ? <Empty>No relationships recorded.</Empty> : (
        <div className="table-wrap"><table aria-label="Relationships"><thead><tr><th>From</th><th>Kind</th><th>To</th><th>Outcome</th></tr></thead>
          <tbody>{t.edges.map((e, i) => <tr key={i}><td className="mono">{e.source}</td><td>{e.kind}</td><td className="mono">{e.target}</td><td>{e.outcome ? `${e.outcome} ×${e.count}` : ""}</td></tr>)}</tbody></table></div>
      )}
    </>
  );
}

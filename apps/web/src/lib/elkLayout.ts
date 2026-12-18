/**
 * ELK layout, run in a Web Worker when the browser allows it and on the main thread otherwise.
 * The fallback also covers a worker that fails to start or does not answer in time, so the
 * graph always renders. Layout is deterministic for the same input.
 */
import ElkBundled from "elkjs/lib/elk.bundled.js";
import ElkApi from "elkjs/lib/elk-api.js";

export type LayoutIn = { id: string; width: number; height: number };
export type LayoutEdge = { id: string; source: string; target: string };
export type Placed = Map<string, { x: number; y: number }>;
export type LayoutResult = { positions: Placed; engine: "worker" | "main" };

const OPTIONS = {
  "elk.algorithm": "layered",
  "elk.direction": "RIGHT",
  "elk.spacing.nodeNode": "28",
  "elk.layered.spacing.nodeNodeBetweenLayers": "90",
  "elk.layered.considerModelOrder.strategy": "NODES_AND_EDGES",
  "elk.separateConnectedComponents": "true",
  "elk.spacing.componentComponent": "40",
};

let worker: { elk: InstanceType<typeof ElkApi>; raw: Worker } | null | undefined;

function getWorker() {
  if (worker !== undefined) return worker;
  try {
    if (typeof Worker === "undefined") throw new Error("no Worker");
    const raw = new Worker(new URL("elkjs/lib/elk-worker.min.js", import.meta.url));
    worker = { elk: new ElkApi({ workerFactory: () => raw }), raw };
  } catch {
    worker = null;
  }
  return worker;
}

const graphOf = (nodes: LayoutIn[], edges: LayoutEdge[]) => ({
  id: "root",
  layoutOptions: OPTIONS,
  children: nodes.map((n) => ({ id: n.id, width: n.width, height: n.height })),
  edges: edges.map((e) => ({ id: e.id, sources: [e.source], targets: [e.target] })),
});

const collect = (res: { children?: { id: string; x?: number; y?: number }[] }): Placed => new Map((res.children ?? []).map((c) => [c.id, { x: c.x ?? 0, y: c.y ?? 0 }]));

export async function layoutGraph(nodes: LayoutIn[], edges: LayoutEdge[], timeoutMs = 4000): Promise<LayoutResult> {
  const w = getWorker();
  if (w) {
    try {
      const res = await Promise.race([
        w.elk.layout(graphOf(nodes, edges)),
        new Promise<never>((_, rej) => setTimeout(() => rej(new Error("worker timeout")), timeoutMs)),
      ]);
      return { positions: collect(res), engine: "worker" };
    } catch {
      w.raw.terminate();
      worker = null; // do not try the worker again this session
    }
  }
  const res = await new ElkBundled().layout(graphOf(nodes, edges));
  return { positions: collect(res), engine: "main" };
}

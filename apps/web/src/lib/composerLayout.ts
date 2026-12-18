/**
 * Deterministic layout for the policy composer.
 *
 * Rules are evaluated in document order, so the graph is one column in that order: the policy
 * node on top, then rule 1, rule 2, ... Node boxes are sized from their text (an estimate of
 * glyph width, not the DOM, so the same document always yields the same layout and tests need
 * no browser), and each node is placed below the previous box plus a fixed gap. Overlap is
 * impossible by construction. ELK is not used here because it can reorder nodes.
 */
import type { PolicyDoc, Rule } from "./policyGraph";

export const CHAR_W = 7; // px per character at the node font size
export const LINE_H = 16;
export const PAD_X = 14;
export const PAD_Y = 10;
export const GAP_Y = 34;
export const MIN_W = 240;
export const MAX_W = 380;
export const MAX_TOOL_LINES = 3;
export const MAX_COND_CHARS = 90;

export type NodeBox = {
  id: string;
  kind: "policy" | "rule";
  index: number; // rule position in evaluation order (-1 for the policy node)
  x: number;
  y: number;
  w: number;
  h: number;
  title: string;
  lines: string[];
  effect?: Rule["effect"];
  truncated: boolean;
};
export type EdgeSpec = { id: string; source: string; target: string; label?: string };
export type Layout = { nodes: NodeBox[]; edges: EdgeSpec[]; width: number; height: number };

const textW = (s: string): number => s.length * CHAR_W;

/** Wraps on commas/spaces to a pixel width; very long unbroken tokens are hard-split. */
export function wrap(text: string, maxPx: number, maxLines: number): { lines: string[]; truncated: boolean } {
  const per = Math.max(8, Math.floor(maxPx / CHAR_W));
  const words = text.split(/(?<=[,\s])/);
  const lines: string[] = [];
  let cur = "";
  const push = (s: string) => { lines.push(s.trimEnd()); };
  for (let w of words) {
    while (w.length > per) {
      if (cur) { push(cur); cur = ""; }
      push(w.slice(0, per));
      w = w.slice(per);
    }
    if ((cur + w).length > per) { push(cur); cur = w; } else cur += w;
  }
  if (cur) push(cur);
  if (lines.length <= maxLines) return { lines, truncated: false };
  const kept = lines.slice(0, maxLines);
  const last = kept[maxLines - 1] ?? "";
  kept[maxLines - 1] = `${last.slice(0, Math.max(0, per - 1))}…`;
  return { lines: kept, truncated: true };
}

export function conditionSummary(when: Rule["when"]): string {
  if (!when) return "always";
  const s = JSON.stringify(when);
  if (s === '{"all":[]}') return "always";
  return s.length > MAX_COND_CHARS ? `${s.slice(0, MAX_COND_CHARS - 1)}…` : s;
}

const EFFECT_LABEL: Record<Rule["effect"], string> = { allow: "ALLOW", deny: "DENY", require_approval: "REQUIRE APPROVAL" };
export const effectLabel = (e: Rule["effect"]): string => EFFECT_LABEL[e] ?? String(e).toUpperCase();

export function layoutRules(doc: PolicyDoc): Layout {
  const rules = Array.isArray(doc.rules) ? doc.rules : [];
  const nodes: NodeBox[] = [];
  const edges: EdgeSpec[] = [];
  const title = `Policy: ${String(doc.name ?? "")}`;
  const pw = Math.min(MAX_W, Math.max(MIN_W, textW(title) + 2 * PAD_X));
  const pl = wrap(title, pw - 2 * PAD_X, 2);
  nodes.push({ id: "policy", kind: "policy", index: -1, x: 0, y: 0, w: pw, h: pl.lines.length * LINE_H + 2 * PAD_Y + LINE_H, title, lines: [...pl.lines, `${rules.length} rule${rules.length === 1 ? "" : "s"}, evaluated top to bottom`], truncated: pl.truncated });

  // First pass: sizes. Width is the widest content, bounded.
  const prepared = rules.map((r, i) => {
    const head = `${i + 1}. ${r.id} · ${effectLabel(r.effect)}`;
    const tools = (Array.isArray(r.tools) ? r.tools : []).join(", ") || "(no tools)";
    const cond = `when: ${conditionSummary(r.when)}`;
    const desired = Math.max(textW(head), Math.min(textW(tools), MAX_W), Math.min(textW(cond), MAX_W)) + 2 * PAD_X;
    const w = Math.min(MAX_W, Math.max(MIN_W, desired));
    const inner = w - 2 * PAD_X;
    const hw = wrap(head, inner, 1);
    const tw = wrap(tools, inner, MAX_TOOL_LINES);
    const cw = wrap(cond, inner, 2);
    const lines = [...hw.lines, ...tw.lines, ...cw.lines];
    return { r, i, w, lines, truncated: hw.truncated || tw.truncated || cw.truncated, h: lines.length * LINE_H + 2 * PAD_Y };
  });
  const width = Math.max(pw, ...prepared.map((p) => p.w));
  let y = nodes[0]!.h + GAP_Y;
  nodes[0]!.x = (width - pw) / 2;
  let prev = "policy";
  for (const p of prepared) {
    const id = `rule:${p.i}:${p.r.id}`;
    nodes.push({ id, kind: "rule", index: p.i, x: (width - p.w) / 2, y, w: p.w, h: p.h, title: p.r.id, lines: p.lines, effect: p.r.effect, truncated: p.truncated });
    edges.push({ id: `e:${prev}->${id}`, source: prev, target: id, label: prev === "policy" ? "first" : "then" });
    prev = id;
    y += p.h + GAP_Y;
  }
  return { nodes, edges, width, height: Math.max(0, y - GAP_Y) };
}

export function overlaps(a: NodeBox, b: NodeBox): boolean {
  return a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
}

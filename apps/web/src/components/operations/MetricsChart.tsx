"use client";
import { useState } from "react";
import type { StateModel } from "@/lib/operationMetrics";
import css from "./operations.module.css";

const ROW = 32;
const LABEL_W = 110;
const VALUE_W = 110;
const WIDTH = 600;

/** Horizontal bar chart of calls by state plus a table with the same rows. */
export function MetricsChart({ model, caption }: { model: StateModel; caption: string }) {
  const [active, setActive] = useState<string | null>(null);
  const barW = WIDTH - LABEL_W - VALUE_W;
  const height = model.rows.length * ROW + 8;
  const sel = model.rows.find((r) => r.state === active);
  return (
    <figure style={{ margin: 0 }} data-testid="state-chart">
      <svg className={css.chart} viewBox={`0 0 ${WIDTH} ${height}`} role="group" aria-label={`${caption}: bar chart`}>
        {model.rows.map((r, i) => {
          const y = i * ROW + 4;
          const w = model.max > 0 ? (r.count / model.max) * barW : 0;
          return (
            <g key={r.state} className={css.bar} tabIndex={0} role="img" data-testid="state-bar" data-state={r.state} data-count={r.count}
              aria-label={`${r.state}: ${r.count} calls, ${r.share} of ${model.total}`}
              onMouseEnter={() => setActive(r.state)} onMouseLeave={() => setActive(null)}
              onFocus={() => setActive(r.state)} onBlur={() => setActive(null)}>
              <text className={css.label} x={0} y={y + 18}>{r.state}</text>
              <rect className={css.track} x={LABEL_W} y={y} width={barW} height={ROW - 8} rx={3} />
              <rect className={css[r.tone]} x={LABEL_W} y={y} width={w} height={ROW - 8} rx={3} />
              <text className={css.value} x={LABEL_W + barW + 8} y={y + 18}>{r.count} ({r.share})</text>
            </g>
          );
        })}
      </svg>
      <p className={`muted ${css.detail}`} aria-live="polite" data-testid="state-detail">
        {sel ? `${sel.state}: ${sel.count} of ${model.total} calls (${sel.share})` : "Hover or focus a bar for details."}
      </p>
      <figcaption className="muted">Text alternative</figcaption>
      <table className={css.table} aria-label={caption} data-testid="state-table">
        <thead><tr><th scope="col">State</th><th scope="col" className="num">Calls</th><th scope="col" className="num">Share</th></tr></thead>
        <tbody>
          {model.rows.map((r) => (
            <tr key={r.state} data-state={r.state}><th scope="row">{r.state}</th><td className="num">{r.count}</td><td className="num">{r.share}</td></tr>
          ))}
        </tbody>
        <tfoot><tr><th scope="row">Total (backend)</th><td className="num" data-testid="calls-total-cell">{model.total}</td><td /></tr></tfoot>
      </table>
    </figure>
  );
}

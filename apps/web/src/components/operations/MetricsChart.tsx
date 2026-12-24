"use client";
import { useEffect, useRef, useState } from "react";
import { chartLayout, type StateModel } from "@/lib/operationMetrics";
import css from "./operations.module.css";

/** Used before the first measurement (server render) and where ResizeObserver is missing. */
const DEFAULT_WIDTH = 600;

/** Horizontal bar chart of calls by state plus a table with the same rows. */
export function MetricsChart({ model, caption }: { model: StateModel; caption: string }) {
  const [active, setActive] = useState<string | null>(null);
  const [width, setWidth] = useState(DEFAULT_WIDTH);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const el = box.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver((entries) => {
      const w = entries[0]?.contentRect.width;
      if (w && w > 0) setWidth(Math.floor(w));
    });
    ro.observe(el);
    return () => ro.disconnect();
  }, []);

  const layout = chartLayout(width, model.rows.length);
  const sel = model.rows.find((r) => r.state === active);
  return (
    <figure className={css.figure} data-testid="state-chart" data-layout={layout.narrow ? "narrow" : "wide"}>
      <div ref={box} className={css.chartBox}>
        <svg className={css.chart} width={layout.width} height={layout.height} viewBox={`0 0 ${layout.width} ${layout.height}`} role="group" aria-label={`${caption}: bar chart`}>
          {model.rows.map((r, i) => {
            const g = layout.bars[i]!;
            const w = model.max > 0 ? (r.count / model.max) * g.barW : 0;
            return (
              <g key={r.state} className={css.bar} tabIndex={0} role="img" data-testid="state-bar" data-state={r.state} data-count={r.count}
                aria-label={`${r.state}: ${r.count} calls, ${r.share} of ${model.total}`}
                onMouseEnter={() => setActive(r.state)} onMouseLeave={() => setActive(null)}
                onFocus={() => setActive(r.state)} onBlur={() => setActive(null)}>
                <text className={css.label} x={g.labelX} y={g.labelY} data-part="label">{r.state}</text>
                <rect className={css.track} x={g.barX} y={g.barY} width={g.barW} height={g.barH} rx={3} />
                <rect className={css[r.tone]} x={g.barX} y={g.barY} width={w} height={g.barH} rx={3} />
                <text className={css.value} x={g.valueX} y={g.valueY} textAnchor={g.valueAnchor} data-part="value">{r.count} ({r.share})</text>
              </g>
            );
          })}
        </svg>
      </div>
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

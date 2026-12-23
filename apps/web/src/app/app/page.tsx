"use client";

import { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { DEFAULT_RANGE, parseRange, RANGES, STORAGE_KEY, type RangeKey } from "@/lib/ranges";
import { formatTime } from "@/lib/format";
import { Badge, Empty, ErrorBox, Loading } from "@/components/ui";
import { MetricsChart } from "@/components/operations/MetricsChart";
import { buildStateModel, gatewayCells, latencyCells } from "@/lib/operationMetrics";

type Summary = {
  range: { key: string; minutes: number; from: string; to: string; tz: string };
  calls_by_state: Record<string, number>;
  calls_total: number;
  latency_us: { samples: number; p50: number | null; p95: number | null; p99: number | null; basis: string };
  gateway_overhead: { scope: string; samples: number; p50_us: number | null; p95_us: number | null };
  last_call_at: string | null;
  current: { active_tasks: number; pending_approvals: number; ledger_head: number };
};
type Alert = { id: string; rule: string; severity: string; message: string; state: string; created_at: string };

export default function Overview() {
  const [range, setRange] = useState<RangeKey>(DEFAULT_RANGE);
  useEffect(() => { setRange(parseRange(window.localStorage.getItem(STORAGE_KEY))); }, []);
  const choose = (r: RangeKey) => { setRange(r); window.localStorage.setItem(STORAGE_KEY, r); };

  const s = useQuery({ queryKey: ["summary", range], queryFn: () => api<Summary>(`/v1/metrics/summary?range=${range}`), refetchInterval: 5000, placeholderData: (prev) => prev });
  const a = useQuery({ queryKey: ["alerts"], queryFn: () => api<Alert[]>("/v1/alerts"), refetchInterval: 5000 });

  if (s.isLoading) return <Loading what="summary" />;
  if (!s.data) return <ErrorBox error={s.error} retry={() => void s.refetch()} />;
  const d = s.data;
  const stale = s.isError; // last good data is kept while a refresh fails
  const openAlerts = a.data?.filter((x) => x.state === "open") ?? [];
  const label = RANGES.find((r) => r.key === d.range.key)?.label ?? d.range.key;

  return (
    <>
      <h1>Overview</h1>
      <div className="row" style={{ justifyContent: "space-between" }}>
        <div>
          <label htmlFor="range">Time range</label>
          <select id="range" value={range} onChange={(e) => choose(parseRange(e.target.value))} style={{ width: "auto" }}>
            {RANGES.map((r) => <option key={r.key} value={r.key}>{r.label}</option>)}
          </select>
        </div>
        <div className="row">
          {s.isFetching && <span className="muted" role="status">Refreshing…</span>}
          <button onClick={() => void s.refetch()} disabled={s.isFetching}>Refresh</button>
        </div>
      </div>
      <p className="muted" data-testid="range-label">
        Computed by the backend from persisted records. Showing {label.toLowerCase()}: {formatTime(d.range.from)} to {formatTime(d.range.to)} ({d.range.tz}).
      </p>
      {stale && <p role="alert" className="err" data-testid="stale">Could not refresh. These figures are from {formatTime(d.range.to)} and may be out of date. <button onClick={() => void s.refetch()}>Try again</button></p>}

      <h2>Right now</h2>
      <p className="muted">These do not depend on the time range.</p>
      <div className="grid">
        <div className="card"><div className="muted">Active tasks</div><div className="n">{d.current.active_tasks}</div></div>
        <div className="card"><div className="muted">Pending approvals</div><div className="n">{d.current.pending_approvals}</div></div>
        <div className="card"><div className="muted">Ledger head (sequence)</div><div className="n">{d.current.ledger_head}</div></div>
      </div>

      <h2>In the selected range</h2>
      <div className="grid">
        <div className="card"><div className="muted">Tool calls ({label.toLowerCase()})</div><div className="n" data-testid="calls-total">{d.calls_total}</div></div>
        <div className="card"><div className="muted">Last call</div><div className="mono">{d.last_call_at ? formatTime(d.last_call_at) : "none in this range"}</div></div>
      </div>
      <h2>Call outcomes</h2>
      {d.calls_total === 0 ? <Empty>No tool calls in this range. Try a longer range, or run an agent task.</Empty> : (
        <MetricsChart model={buildStateModel(d.calls_by_state, d.calls_total)} caption={`Tool calls by outcome, ${label.toLowerCase()}`} />
      )}

      <h2>Call duration</h2>
      <p className="muted">{d.latency_us.basis}. Samples: <span data-testid="latency-samples">{d.latency_us.samples}</span>.</p>
      {d.latency_us.samples === 0 ? <Empty>No completed calls with a recorded duration in this range.</Empty> : (
        <div className="grid">
          {latencyCells(d.latency_us).map((c) => <div key={c.label} className="card" data-testid={`latency-${c.label}`}><div className="muted">{c.label}</div><div className="n">{c.text}</div></div>)}
        </div>
      )}

      <section aria-labelledby="gw-h" data-testid="gateway-overhead">
      <h2 id="gw-h">Gateway overhead</h2>
      <p className="muted">Receive-to-dispatch time added by the gateway, separate from call duration. Scope: {d.gateway_overhead.scope}. It does not follow the time range. Samples: {d.gateway_overhead.samples}.</p>
      {d.gateway_overhead.samples === 0 ? <Empty>No calls handled by this API process yet.</Empty> : (
        <div className="grid">
          {gatewayCells(d.gateway_overhead).map((c) => <div key={c.label} className="card" data-testid={`gateway-${c.label}`}><div className="muted">{c.label}</div><div className="n">{c.text}</div></div>)}
        </div>
      )}
      </section>

      <h2>Open alerts</h2>
      {a.error ? <ErrorBox error={a.error} retry={() => void a.refetch()} /> : openAlerts.length === 0 ? <Empty>No open alerts.</Empty> : (
        <ul>{openAlerts.slice(0, 8).map((x) => <li key={x.id}><Badge tone="alert">{x.rule}</Badge> {x.message}</li>)}</ul>
      )}
    </>
  );
}

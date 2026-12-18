"use client";

import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { Badge, Empty, ErrorBox, Loading, stateTone } from "@/components/ui";

type Summary = {
  window_minutes: number;
  calls_by_state: Record<string, number>;
  latency_us: { samples: number; p50: number | null; p95: number | null; p99: number | null };
  active_tasks: number;
  pending_approvals: number;
  ledger_head: number;
};
type Alert = { id: string; rule: string; severity: string; message: string; state: string; created_at: string };

const ms = (us: number | null) => (us === null ? "n/a" : `${(us / 1000).toFixed(1)} ms`);

export default function Overview() {
  const s = useQuery({ queryKey: ["summary"], queryFn: () => api<Summary>("/v1/metrics/summary"), refetchInterval: 3000 });
  const a = useQuery({ queryKey: ["alerts"], queryFn: () => api<Alert[]>("/v1/alerts"), refetchInterval: 5000 });
  if (s.isLoading) return <Loading what="summary" />;
  if (s.error) return <ErrorBox error={s.error} retry={() => void s.refetch()} />;
  const d = s.data!;
  const total = Object.values(d.calls_by_state).reduce((x, y) => x + y, 0);
  return (
    <>
      <h1>Overview</h1>
      <p className="muted">Computed by the backend from persisted records. Window: last {d.window_minutes} minutes.</p>
      <div className="grid">
        <div className="card"><div className="muted">Active tasks</div><div className="n">{d.active_tasks}</div></div>
        <div className="card"><div className="muted">Pending approvals</div><div className="n">{d.pending_approvals}</div></div>
        <div className="card"><div className="muted">Tool calls in window</div><div className="n">{total}</div></div>
        <div className="card"><div className="muted">Ledger head (sequence)</div><div className="n">{d.ledger_head}</div></div>
      </div>
      <h2>Call outcomes</h2>
      {total === 0 ? <Empty>No tool calls in this window.</Empty> : (
        <div className="row">{Object.entries(d.calls_by_state).map(([k, v]) => <Badge key={k} tone={stateTone(k)}>{k}: {v}</Badge>)}</div>
      )}
      <h2>Latency (persisted call durations)</h2>
      {d.latency_us.samples === 0 ? <Empty>No completed calls with a measured duration yet.</Empty> : (
        <div className="grid">
          <div className="card"><div className="muted">p50</div><div className="n">{ms(d.latency_us.p50)}</div></div>
          <div className="card"><div className="muted">p95</div><div className="n">{ms(d.latency_us.p95)}</div></div>
          <div className="card"><div className="muted">p99</div><div className="n">{ms(d.latency_us.p99)}</div></div>
          <div className="card"><div className="muted">Samples</div><div className="n">{d.latency_us.samples}</div></div>
        </div>
      )}
      <h2>Open alerts</h2>
      {a.data && a.data.filter((x) => x.state === "open").length === 0 ? <Empty>No open alerts.</Empty> : (
        <ul>{a.data?.filter((x) => x.state === "open").slice(0, 8).map((x) => <li key={x.id}><Badge tone="alert">{x.rule}</Badge> {x.message}</li>)}</ul>
      )}
    </>
  );
}

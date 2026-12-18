"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { Badge, Empty, Loading } from "@/components/ui";
import { formatTime } from "@/lib/format";

type Ready = { ok: boolean; checks: Record<string, { ok: boolean; [k: string]: unknown }> };
type Alert = { id: string; rule: string; severity: string; message: string; state: string; created_at: string };

async function readiness(): Promise<Ready> {
  // 503 carries the same JSON body, so read it directly instead of treating it as an error.
  const res = await fetch("/v1/health/ready", { cache: "no-store" });
  return (await res.json()) as Ready;
}

export default function Health() {
  const qc = useQueryClient();
  const ready = useQuery({ queryKey: ["ready"], queryFn: readiness, refetchInterval: 4000 });
  const alerts = useQuery({ queryKey: ["alerts"], queryFn: () => api<Alert[]>("/v1/alerts"), refetchInterval: 4000 });
  const ack = useMutation({ mutationFn: (id: string) => api(`/v1/alerts/${id}/ack`, { method: "POST" }), onSuccess: () => void qc.invalidateQueries({ queryKey: ["alerts"] }) });
  return (
    <>
      <h1>Health and alerts</h1>
      <h2>Readiness checks (live probes)</h2>
      {ready.isLoading ? <Loading what="health" /> : (
        <div className="table-wrap"><table aria-label="Readiness"><thead><tr><th>Check</th><th>Status</th><th>Detail</th></tr></thead>
          <tbody>{Object.entries(ready.data?.checks ?? {}).map(([name, c]) => (
            <tr key={name}><td className="mono">{name}</td><td><Badge tone={c.ok ? "ok" : "deny"}>{c.ok ? "ok" : "failing"}</Badge></td>
              <td className="mono">{Object.entries(c).filter(([k]) => k !== "ok").map(([k, v]) => `${k}=${String(v)}`).join(" ")}</td></tr>))}</tbody></table></div>
      )}
      <h2>Alerts (raised by backend rules)</h2>
      {alerts.data?.length === 0 ? <Empty>No alerts.</Empty> : (
        <div className="table-wrap"><table aria-label="Alerts"><thead><tr><th>Time</th><th>Rule</th><th>Severity</th><th>Message</th><th /></tr></thead>
          <tbody>{alerts.data?.map((a) => (
            <tr key={a.id}><td className="mono">{formatTime(a.created_at)}</td><td>{a.rule}</td><td><Badge tone="alert">{a.severity}</Badge></td><td>{a.message}</td>
              <td>{a.state === "open" ? <button onClick={() => ack.mutate(a.id)}>Acknowledge</button> : <span className="muted">acknowledged</span>}</td></tr>))}</tbody></table></div>
      )}
    </>
  );
}

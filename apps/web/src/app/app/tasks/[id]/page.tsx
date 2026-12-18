"use client";

import Link from "next/link";
import { use, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type Envelope, type Task } from "@/lib/api";
import { formatDurationUs, formatTime, shortId } from "@/lib/format";
import { Badge, Empty, ErrorBox, Json, Loading, stateTone } from "@/components/ui";
import { can } from "@/lib/access";
import { useSession } from "../../layout";

type Call = { id: string; seq: number; tool: string; state: string; error_code: string | null; duration_us: number | null; created_at: string };

export default function TaskPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const me = useSession();
  const qc = useQueryClient();
  const [reason, setReason] = useState("");
  const task = useQuery({ queryKey: ["task", id], queryFn: () => api<Task>(`/v1/tasks/${id}`), refetchInterval: 3000 });
  const calls = useQuery({ queryKey: ["calls", id], queryFn: () => api<Call[]>(`/v1/tasks/${id}/calls`), refetchInterval: 3000 });
  const events = useQuery({ queryKey: ["task-events", id], queryFn: () => api<Envelope[]>(`/v1/events?task_id=${id}&limit=200`), refetchInterval: 4000 });
  const revoke = useMutation({
    mutationFn: () => api(`/v1/tasks/${id}/revoke`, { json: { reason } }),
    onSuccess: () => void qc.invalidateQueries(),
  });
  if (task.isLoading) return <Loading what="task" />;
  if (task.error) return <ErrorBox error={task.error} />;
  const t = task.data!;
  return (
    <>
      <h1>Task <span className="mono">{shortId(t.id)}</span> <Badge tone={stateTone(t.state)}>{t.state}</Badge></h1>
      <p className="muted">Agent {t.agent}. Budget {t.calls_used}/{t.budget}. Expires {formatTime(t.expires_at)}. {t.revoke_reason ? `Ended: ${t.revoke_reason}` : ""}</p>
      <p>Objective (untrusted text): {t.objective}</p>
      <h2>Authority (immutable grant)</h2>
      <Json value={t.grant} />
      <p className="mono muted">grant hash {t.grant_hash}</p>
      {t.state === "active" && can(me, ["POST", "/v1/tasks/{task_id}/revoke"]) && (
        <div className="card">
          <label htmlFor="reason">Revoke this task. The next call from its token is denied.</label>
          <input id="reason" value={reason} onChange={(e) => setReason(e.target.value)} maxLength={500} />
          <button className="danger" style={{ marginTop: "0.6rem" }} disabled={!reason || revoke.isPending}
            onClick={() => { if (window.confirm("Revoke this task? Pending approvals will be cancelled.")) revoke.mutate(); }}>Revoke task</button>
          {revoke.error && <p className="err" role="alert">{String(revoke.error)}</p>}
        </div>
      )}
      <h2>Calls</h2>
      {calls.data?.length === 0 ? <Empty>No calls recorded for this task.</Empty> : (
        <div className="table-wrap"><table aria-label="Calls">
          <thead><tr><th>#</th><th>Tool</th><th>State</th><th>Code</th><th>Duration</th><th>Time</th></tr></thead>
          <tbody>{calls.data?.map((c) => (
            <tr key={c.id}><td>{c.seq}</td><td><Link href={`/app/calls/${c.id}`}>{c.tool}</Link></td>
              <td><Badge tone={stateTone(c.state)}>{c.state}</Badge></td><td className="mono">{c.error_code ?? ""}</td>
              <td className="mono">{formatDurationUs(c.duration_us)}</td><td className="mono">{formatTime(c.created_at)}</td></tr>))}
          </tbody></table></div>
      )}
      <h2>Events for this task</h2>
      <p className="muted">{events.data?.length ?? 0} events</p>
    </>
  );
}

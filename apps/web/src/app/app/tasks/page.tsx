"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type Task } from "@/lib/api";
import { formatTime, shortId } from "@/lib/format";
import { Badge, Empty, ErrorBox, Loading, stateTone } from "@/components/ui";
import { can } from "@/lib/access";
import { describeError } from "@/lib/errors";
import { useSession } from "../layout";

type Agent = { id: string; name: string };
const TEMPLATE = {
  tools: {
    "filesystem__read_file": { path_prefixes: ["/public/"] },
    "postgres__select_rows": { tables: { customers: ["id", "plan"] }, max_rows: 10 },
  },
  budget: { max_calls: 20 },
  ttl_seconds: 600,
};

export default function Tasks() {
  const me = useSession();
  const qc = useQueryClient();
  const tasks = useQuery({ queryKey: ["tasks"], queryFn: () => api<Task[]>("/v1/tasks"), refetchInterval: 3000 });
  const agents = useQuery({ queryKey: ["agents"], queryFn: () => api<Agent[]>("/v1/agents") });
  const [grant, setGrant] = useState(JSON.stringify(TEMPLATE, null, 2));
  const [created, setCreated] = useState<{ task_id: string; token: string | null; expires_at: string } | null>(null);
  const canIssue = can(me, ["POST", "/v1/tasks"]);

  const create = useMutation({
    mutationFn: (v: { agent_id: string; objective: string }) =>
      api<{ task_id: string; token: string | null; expires_at: string }>("/v1/tasks", {
        json: { ...v, grant: JSON.parse(grant) as unknown },
        headers: { "Idempotency-Key": crypto.randomUUID() },
      }),
    onSuccess: (r) => { setCreated(r); void qc.invalidateQueries({ queryKey: ["tasks"] }); },
  });
  const newAgent = useMutation({
    mutationFn: (name: string) => api("/v1/agents", { json: { name } }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["agents"] }),
  });

  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const f = new FormData(e.currentTarget);
    create.mutate({ agent_id: String(f.get("agent")), objective: String(f.get("objective")) });
  }

  return (
    <>
      <h1>Tasks</h1>
      {tasks.isLoading ? <Loading what="tasks" /> : tasks.error ? <ErrorBox error={tasks.error} retry={() => void tasks.refetch()} /> : tasks.data?.length === 0 ? (
        <Empty>No tasks have been issued.</Empty>
      ) : (
        <div className="table-wrap">
          <table aria-label="Tasks">
            <thead><tr><th>Task</th><th>Agent</th><th>State</th><th>Budget</th><th>Expires</th><th>Objective</th></tr></thead>
            <tbody>
              {tasks.data?.map((t) => (
                <tr key={t.id} data-testid="task-row">
                  <td className="mono"><Link href={`/app/tasks/${t.id}`}>{shortId(t.id)}</Link></td>
                  <td>{t.agent}</td>
                  <td><Badge tone={stateTone(t.state)}>{t.state}</Badge></td>
                  <td className="mono">{t.calls_used}/{t.budget}</td>
                  <td className="mono">{formatTime(t.expires_at)}</td>
                  <td>{t.objective}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {canIssue && (
        <>
          <h2>Issue a task</h2>
          <form onSubmit={submit} className="card">
            <label htmlFor="agent">Agent</label>
            <select id="agent" name="agent" required defaultValue="">
              <option value="" disabled>Select an agent</option>
              {agents.data?.map((a) => <option key={a.id} value={a.id}>{a.name}</option>)}
            </select>
            <div className="row" style={{ marginTop: "0.5rem" }}>
              <input aria-label="New agent name" id="newagent" placeholder="register agent: name" pattern="[a-z0-9_.\-]{1,64}" style={{ maxWidth: "16rem" }} />
              <button type="button" onClick={() => { const el = document.getElementById("newagent") as HTMLInputElement; if (el.value) newAgent.mutate(el.value); }}>Register agent</button>
            </div>
            <label htmlFor="objective">Objective (free text, stored as untrusted)</label>
            <input id="objective" name="objective" required maxLength={2000} />
            <label htmlFor="grant">Grant (validated by the server against the active policy)</label>
            <textarea id="grant" value={grant} onChange={(e) => setGrant(e.target.value)} spellCheck={false} />
            <div className="row" style={{ marginTop: "0.8rem" }}>
              <button className="primary" disabled={create.isPending}>Issue task</button>
            </div>
            {create.error && <p className="err" role="alert">{describeError(create.error).title}. {describeError(create.error).detail}</p>}
          </form>
          {created?.token && (
            <div className="card" role="status">
              <strong>Task token (shown once):</strong>
              <pre data-testid="task-token">{created.token}</pre>
              <p className="muted">Use as <span className="mono">Authorization: Bearer …</span> against <span className="mono">/mcp</span>. It cannot be shown again; revoke the task if it is lost.</p>
            </div>
          )}
        </>
      )}
    </>
  );
}

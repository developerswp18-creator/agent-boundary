"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { can } from "@/lib/access";
import { useSession } from "@/lib/session";
import { formatTime, shortId } from "@/lib/format";
import { Badge, Empty, ErrorBox, Loading, PageHeader } from "@/components/ui";
import { ConfigNotice } from "@/features/agent/ConfigNotice";
import { StartRun } from "@/features/agent/StartRun";
import { runTone, stateLabel, type AgentConfig, type AgentRun } from "@/features/agent/model";
import "@/features/agent/agent.css";

export default function AgentRuns() {
  const me = useSession();
  const router = useRouter();
  const cfg = useQuery({ queryKey: ["agent-config"], queryFn: () => api<AgentConfig>("/v1/agent-runs/config"), refetchInterval: 15000 });
  const runs = useQuery({ queryKey: ["agent-runs"], queryFn: () => api<AgentRun[]>("/v1/agent-runs"), refetchInterval: 3000 });
  const mayStart = can(me, ["POST", "/v1/agent-runs"]);

  return (
    <>
      <PageHeader
        eyebrow="Agent runtime"
        title="AI agent"
        lead="A model plans the work; every tool call it makes goes through the governed gateway with the task's token, so the grant, the active policy, approvals and the budget decide what happens. The model cannot approve anything."
      />
      {cfg.error ? <ErrorBox error={cfg.error} retry={() => void cfg.refetch()} /> : <ConfigNotice cfg={cfg.data} />}
      {mayStart && cfg.data?.configured && (
        <>
          <h2>Start a run</h2>
          <StartRun onStarted={(run) => router.push(`/app/agent-runs/${run.id}`)} />
        </>
      )}
      <h2>Runs</h2>
      {runs.isLoading ? <Loading what="agent runs" /> : runs.error ? <ErrorBox error={runs.error} retry={() => void runs.refetch()} /> : !runs.data?.length ? (
        <Empty>No agent runs yet.</Empty>
      ) : (
        <div className="table-wrap">
          <table aria-label="Agent runs">
            <thead><tr><th>Run</th><th>State</th><th>Task</th><th>Operator</th><th>Model</th><th>Usage</th><th>Started</th><th>Objective</th></tr></thead>
            <tbody>
              {runs.data.map((r) => (
                <tr key={r.id} data-testid="agent-run-row">
                  <td className="mono"><Link href={`/app/agent-runs/${r.id}`}>{shortId(r.id)}</Link></td>
                  <td><Badge tone={runTone(r.state)}>{stateLabel(r.state)}</Badge></td>
                  <td className="mono"><Link href={`/app/tasks/${r.task_id}`}>{shortId(r.task_id)}</Link></td>
                  <td>{r.created_by_username}</td>
                  <td className="mono">{r.model}</td>
                  <td className="mono">{r.usage.model_requests} req · {r.usage.tool_calls} tools</td>
                  <td className="mono">{r.created_at ? formatTime(r.created_at) : ""}</td>
                  <td>{r.objective}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

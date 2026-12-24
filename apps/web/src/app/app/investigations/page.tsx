"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { formatTime, shortId } from "@/lib/format";
import { Badge, Empty, ErrorBox, Loading, PageHeader } from "@/components/ui";
import { runTone, stateLabel } from "@/features/agent/model";
import { StartInvestigation } from "@/features/analyst/StartInvestigation";
import { coverageLine, LABEL, type Investigation, type Readiness } from "@/features/analyst/model";
import "@/features/agent/agent.css";
import "@/features/analyst/analyst.css";

export default function Investigations() {
  const router = useRouter();
  const cfg = useQuery({ queryKey: ["analyst-config"], queryFn: () => api<Readiness>("/v1/investigations/config"), refetchInterval: 15000 });
  const list = useQuery({ queryKey: ["investigations"], queryFn: () => api<Investigation[]>("/v1/investigations"), refetchInterval: 4000 });
  return (
    <>
      <PageHeader
        eyebrow="Investigations"
        title="Security analyst"
        lead="A restricted analyst answers questions about recorded executions. It reads evidence of one task through the governed gateway with a read-only grant fixed at an evidence snapshot, and cites what it read. The server checks every citation. It cannot change tasks, policies, approvals or evidence."
      />
      <p className="an-label" role="note">{LABEL}</p>
      {cfg.error ? <ErrorBox error={cfg.error} retry={() => void cfg.refetch()} /> : cfg.data && (
        <section className={`ag-notice${cfg.data.ready ? " ag-ready" : ""}`} aria-label="Analyst configuration" data-testid="analyst-config">
          <strong>{cfg.data.ready ? `Ready · model ${cfg.data.provider.model ?? "?"} via ${cfg.data.provider.endpoint_host ?? cfg.data.provider.provider}` : "The analyst is not available yet"}</strong>
          {cfg.data.reasons.map((r) => <p key={r}>{r}</p>)}
          {!cfg.data.ready && <p className="muted">The server owner configures the model provider, registers the evidence upstream and allows the evidence tools in the active policy (docs/engineering/security-analyst.md). Keys are never entered in this browser.</p>}
          {cfg.data.ready && <p className="muted mono">Per investigation: {cfg.data.limits.max_model_requests} model requests, {cfg.data.limits.max_tool_calls} tool calls, task budget {cfg.data.limits.task_budget}.</p>}
        </section>
      )}
      {cfg.data?.ready && (
        <>
          <h2>New investigation</h2>
          <StartInvestigation onStarted={(inv) => router.push(`/app/investigations/${inv.id}`)} />
        </>
      )}
      <h2>History</h2>
      {list.isLoading ? <Loading what="investigations" /> : list.error ? <ErrorBox error={list.error} retry={() => void list.refetch()} /> : !list.data?.length ? (
        <Empty>No investigations yet.</Empty>
      ) : (
        <div className="table-wrap">
          <table aria-label="Investigations">
            <thead><tr><th>Investigation</th><th>State</th><th>Scope</th><th>Question</th><th>References</th><th>Operator</th><th>Started</th></tr></thead>
            <tbody>
              {list.data.map((i) => (
                <tr key={i.id} data-testid="investigation-row">
                  <td className="mono"><Link href={`/app/investigations/${i.id}`}>{shortId(i.id)}</Link></td>
                  <td><Badge tone={runTone(i.state)}>{stateLabel(i.state)}</Badge></td>
                  <td className="mono">{i.target.kind === "agent_run" ? "run" : "task"} {shortId(i.target.id)}</td>
                  <td>{i.question}</td>
                  <td>{coverageLine(i.validation)}</td>
                  <td>{i.requested_by_username}</td>
                  <td className="mono">{formatTime(i.created_at)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}

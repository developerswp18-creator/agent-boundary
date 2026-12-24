"use client";

import Link from "next/link";
import { use, useEffect } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useEventStream } from "@/lib/events";
import { useSession } from "@/lib/session";
import { describeError } from "@/lib/errors";
import { formatTime, shortId } from "@/lib/format";
import { Badge, ErrorBox, Loading, PageHeader } from "@/components/ui";
import { RunTimeline } from "@/features/agent/RunTimeline";
import { canCancel, codeText, runTone, stateLabel, usageText, type AgentRun, type RunStep } from "@/features/agent/model";
import "@/features/agent/agent.css";

export default function AgentRunPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const me = useSession();
  const qc = useQueryClient();
  const run = useQuery({
    queryKey: ["agent-run", id],
    queryFn: () => api<AgentRun>(`/v1/agent-runs/${id}`),
    refetchInterval: (q) => (q.state.data?.terminal ? false : 2000),
  });
  const steps = useQuery({
    queryKey: ["agent-steps", id],
    queryFn: () => api<RunStep[]>(`/v1/agent-runs/${id}/steps`),
    refetchInterval: () => (run.data?.terminal ? false : 2000),
  });
  // Live progress: the persisted event stream for the run's task (agent.* events carry run_id).
  const stream = useEventStream(run.data ? 0 : null, run.data?.task_id);
  const mine = stream.events.filter((e) => e.payload.run_id === id || e.type.startsWith("toolcall.") || e.type.startsWith("approval.") || e.type.startsWith("policy."));
  const latest = mine.length ? mine[mine.length - 1]?.seq : 0;
  useEffect(() => {
    if (latest) {
      void qc.invalidateQueries({ queryKey: ["agent-run", id] });
      void qc.invalidateQueries({ queryKey: ["agent-steps", id] });
    }
  }, [latest, id, qc]);
  const cancel = useMutation({
    mutationFn: () => api<AgentRun>(`/v1/agent-runs/${id}/cancel`, { method: "POST" }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["agent-run", id] }),
  });

  if (run.isLoading) return <Loading what="agent run" />;
  if (run.error) return <ErrorBox error={run.error} retry={() => void run.refetch()} />;
  const r = run.data!;
  const why = codeText(r.code);
  return (
    <>
      <p><Link href="/app/agent-runs">← All agent runs</Link></p>
      <PageHeader
        eyebrow="Agent run"
        title={<>Agent run <span className="mono">{shortId(r.id)}</span></>}
        actions={<>
          <Badge tone={runTone(r.state)}>{stateLabel(r.state)}</Badge>
          {canCancel(r, me) && <button onClick={() => cancel.mutate()} disabled={cancel.isPending}>Cancel run</button>}
        </>}
      />
      {cancel.error && <p className="err" role="alert">{describeError(cancel.error).title}. {describeError(cancel.error).detail}</p>}
      {r.cancel_requested && !r.terminal && <p className="muted" role="status">Cancellation requested. A tool call already in flight is not interrupted.</p>}
      {r.state === "awaiting_approval" && (
        <p className="ag-notice" role="status">
          The gateway held a tool call for human approval. An approver decides it on the <Link href="/app/approvals">Approvals</Link> page; the run continues by itself afterwards.
        </p>
      )}
      <dl className="kv card">
        <dt>Objective</dt><dd>{r.objective}</dd>
        <dt>Task</dt><dd className="mono"><Link href={`/app/tasks/${r.task_id}`}>{shortId(r.task_id)}</Link> · {r.task.state} · {r.task.calls_used}/{r.task.budget} calls used</dd>
        <dt>Agent</dt><dd>{r.agent}</dd>
        <dt>Started by</dt><dd>{r.created_by_username}</dd>
        <dt>Model</dt><dd className="mono">{r.model} ({r.provider})</dd>
        <dt>Usage</dt><dd className="mono">{usageText(r)}</dd>
        <dt>Started</dt><dd className="mono">{r.created_at ? formatTime(r.created_at) : ""}</dd>
        {r.finished_at && (<><dt>Finished</dt><dd className="mono">{formatTime(r.finished_at)}</dd></>)}
        {r.recoveries > 0 && (<><dt>Recoveries</dt><dd>{r.recoveries}</dd></>)}
        {why && (<><dt>Reason</dt><dd data-testid="agent-run-reason">{why}</dd></>)}
      </dl>
      {r.final_answer !== null && (
        <>
          <h2>Final answer</h2>
          <div className="ag-answer" data-testid="agent-final-answer">{r.final_answer}</div>
          <p className="muted">Written by the model from the tool results above. Check the gateway call records before relying on it.</p>
        </>
      )}
      <h2>Steps</h2>
      {steps.error ? <ErrorBox error={steps.error} /> : steps.data ? <RunTimeline steps={steps.data} /> : <Loading what="steps" />}
      <h2>Gateway events <span className="muted">({stream.status})</span></h2>
      <div className="table-wrap ag-events">
        <table aria-label="Events for this run's task">
          <thead><tr><th>Seq</th><th>Time</th><th>Event</th><th>Call</th></tr></thead>
          <tbody>
            {mine.map((e) => (
              <tr key={e.id}>
                <td className="mono">{e.seq}</td>
                <td className="mono">{formatTime(e.occurred_at)}</td>
                <td className="mono">{e.type}</td>
                <td className="mono">{e.call_id ? <Link href={`/app/calls/${e.call_id}`}>{shortId(e.call_id)}</Link> : ""}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="muted">The signed evidence for these events can be exported from <Link href="/app/evidence">Evidence</Link>.</p>
    </>
  );
}

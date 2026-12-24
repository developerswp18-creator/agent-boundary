"use client";

import Link from "next/link";
import { use, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { useEventStream } from "@/lib/events";
import { useSession } from "@/lib/session";
import { describeError } from "@/lib/errors";
import { formatTime, shortId } from "@/lib/format";
import { Badge, ErrorBox, Loading, PageHeader } from "@/components/ui";
import { RunTimeline } from "@/features/agent/RunTimeline";
import { codeText, runTone, stateLabel, type RunStep } from "@/features/agent/model";
import { Findings } from "@/features/analyst/Findings";
import { StartInvestigation } from "@/features/analyst/StartInvestigation";
import { canCancel, coverageLine, type InvestigationDetail } from "@/features/analyst/model";
import "@/features/agent/agent.css";
import "@/features/analyst/analyst.css";

export default function InvestigationPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const me = useSession();
  const qc = useQueryClient();
  const router = useRouter();
  const [retry, setRetry] = useState(false);
  const inv = useQuery({
    queryKey: ["investigation", id],
    queryFn: () => api<InvestigationDetail>(`/v1/investigations/${id}`),
    refetchInterval: (q) => (q.state.data?.terminal ? false : 2000),
  });
  const steps = useQuery({
    queryKey: ["investigation-steps", id],
    queryFn: () => api<RunStep[]>(`/v1/investigations/${id}/steps`),
    refetchInterval: () => (inv.data?.terminal ? false : 2000),
  });
  // Live progress: the analyst task's own event stream (its gateway calls and agent.* events).
  const stream = useEventStream(inv.data ? 0 : null, inv.data?.analyst_task_id);
  const latest = stream.events.length ? stream.events[stream.events.length - 1]?.seq : 0;
  useEffect(() => {
    if (latest) {
      void qc.invalidateQueries({ queryKey: ["investigation", id] });
      void qc.invalidateQueries({ queryKey: ["investigation-steps", id] });
    }
  }, [latest, id, qc]);
  const cancel = useMutation({
    mutationFn: () => api(`/v1/investigations/${id}/cancel`, { method: "POST" }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["investigation", id] }),
  });

  if (inv.isLoading) return <Loading what="investigation" />;
  if (inv.error) return <ErrorBox error={inv.error} retry={() => void inv.refetch()} />;
  const d = inv.data!;
  const why = codeText(d.code);
  return (
    <>
      <p><Link href="/app/investigations">← All investigations</Link></p>
      <PageHeader
        eyebrow="Investigation"
        title={<>Investigation <span className="mono">{shortId(d.id)}</span></>}
        actions={<>
          <Badge tone={runTone(d.state)}>{stateLabel(d.state)}</Badge>
          {canCancel(d, me) && <button onClick={() => cancel.mutate()} disabled={cancel.isPending}>Cancel</button>}
          {d.terminal && d.requested_by === me.id && <button onClick={() => setRetry((v) => !v)}>Run again</button>}
        </>}
      />
      {cancel.error && <p className="err" role="alert">{describeError(cancel.error).title}. {describeError(cancel.error).detail}</p>}
      <p className="an-label" role="note" data-testid="analyst-label">{d.label}</p>
      {retry && <StartInvestigation initial={{ target: `${d.target.kind}:${d.target.id}`, question: d.question }} onStarted={(n) => router.push(`/app/investigations/${n.id}`)} />}
      <div className="an-grid">
        <div>
          <p className="an-kicker">Question</p>
          <p>{d.question}</p>
          {d.summary !== null && (
            <>
              <p className="an-kicker">Summary (model)</p>
              <div className="ag-answer" data-testid="analyst-summary">{d.summary}</div>
              <p className="muted" data-testid="analyst-coverage">{coverageLine(d.validation)}</p>
            </>
          )}
          {!d.terminal && <p className="muted" role="status">The analyst is working. Steps appear below as they are recorded.</p>}
          <Findings inv={d} />
        </div>
        <aside>
          <dl className="kv card">
            <dt>Scope</dt><dd className="mono"><Link href={`/app/tasks/${d.scope_task_id}`}>task {shortId(d.scope_task_id)}</Link>{d.target.kind === "agent_run" && <> · <Link href={`/app/agent-runs/${d.target.id}`}>run {shortId(d.target.id)}</Link></>}</dd>
            <dt>Snapshot</dt><dd className="mono">events up to seq {d.through_seq}</dd>
            <dt>Signed through</dt><dd className="mono">seq {d.recorded.signed_through_seq}</dd>
            <dt>Analyst task</dt><dd className="mono"><Link href={`/app/tasks/${d.analyst_task_id}`}>{shortId(d.analyst_task_id)}</Link></dd>
            <dt>Model</dt><dd className="mono">{d.model} ({d.provider})</dd>
            <dt>Usage</dt><dd className="mono">{d.usage.model_requests}/{d.usage.max_model_requests} requests · {d.usage.tool_calls}/{d.usage.max_tool_calls} tool calls{d.usage.prompt_tokens !== null ? ` · ${d.usage.prompt_tokens} + ${d.usage.completion_tokens ?? 0} tokens` : ""}</dd>
            <dt>Requested by</dt><dd>{d.requested_by_username}</dd>
            <dt>Started</dt><dd className="mono">{formatTime(d.created_at)}</dd>
            {why && (<><dt>Reason</dt><dd>{why}</dd></>)}
          </dl>
        </aside>
      </div>
      <section className="an-section" aria-labelledby="an-recorded">
        <h2 id="an-recorded">Recorded evidence in scope</h2>
        <p className="muted">Straight from the ledger, not from the model: the events of the scope task up to the snapshot (first {d.recorded.limit}).</p>
        <div className="table-wrap an-recorded">
          <table aria-label="Recorded events in scope">
            <thead><tr><th>Seq</th><th>Time</th><th>Event</th><th>Call</th><th>Signed</th></tr></thead>
            <tbody>
              {d.recorded.events.map((e) => (
                <tr key={e.id}>
                  <td className="mono">{e.seq}</td>
                  <td className="mono">{e.occurred_at ? formatTime(e.occurred_at) : ""}</td>
                  <td className="mono">{e.type}</td>
                  <td className="mono">{e.call_id ? <Link href={`/app/calls/${e.call_id}`}>{shortId(e.call_id)}</Link> : ""}</td>
                  <td>{e.signed ? "yes" : "not yet"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      <section className="an-section" aria-labelledby="an-steps">
        <h2 id="an-steps">Analyst steps <span className="muted">({stream.status})</span></h2>
        {steps.error ? <ErrorBox error={steps.error} /> : steps.data ? <RunTimeline steps={steps.data} /> : <Loading what="steps" />}
      </section>
      <p className="muted">Signed evidence can be exported and verified from <Link href="/app/evidence">Evidence</Link>.</p>
    </>
  );
}

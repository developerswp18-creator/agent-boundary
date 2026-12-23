"use client";

import { useState, type FormEvent } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { describeError } from "@/lib/errors";
import { formatTime, shortId } from "@/lib/format";
import { Empty, ErrorBox, Loading } from "@/components/ui";
import { EXAMPLE_QUESTIONS, type Investigation, type TargetChoice } from "./model";

/** Start an investigation of a task or one of its agent runs that the caller may read. */
export function StartInvestigation({ onStarted, initial }: { onStarted: (inv: Investigation) => void; initial?: { target: string; question: string } }) {
  const targets = useQuery({ queryKey: ["analyst-targets"], queryFn: () => api<TargetChoice[]>("/v1/investigations/targets"), refetchInterval: 10000 });
  const [target, setTarget] = useState(initial?.target ?? "");
  const [question, setQuestion] = useState(initial?.question ?? "");
  const [key, setKey] = useState(() => crypto.randomUUID());
  const start = useMutation({
    mutationFn: () => {
      const [kind, id] = target.split(":") as ["task" | "agent_run", string];
      return api<Investigation>("/v1/investigations", { json: { target_kind: kind, target_id: id, question }, headers: { "Idempotency-Key": key } });
    },
    onSuccess: (inv) => { setKey(crypto.randomUUID()); onStarted(inv); },
  });

  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    start.mutate();
  }

  if (targets.isLoading) return <Loading what="investigation targets" />;
  if (targets.error) return <ErrorBox error={targets.error} retry={() => void targets.refetch()} />;
  if (!targets.data?.length) return <Empty>There are no tasks you may investigate yet.</Empty>;
  const err = start.error ? describeError(start.error) : null;
  return (
    <form className="card" onSubmit={submit} aria-label="Start an investigation">
      <label htmlFor="an-target">Scope: task or agent run</label>
      <select id="an-target" required value={target} onChange={(e) => { setTarget(e.target.value); setKey(crypto.randomUUID()); }}>
        <option value="" disabled>Select what to investigate</option>
        {targets.data.map((t) => (
          <optgroup key={t.task_id} label={`Task ${shortId(t.task_id)} · ${t.agent} · ${t.state} · ${t.events} events`}>
            <option value={`task:${t.task_id}`}>Whole task {shortId(t.task_id)} ({t.calls_used}/{t.budget} calls, {formatTime(t.created_at)})</option>
            {t.agent_runs.map((r) => <option key={r.id} value={`agent_run:${r.id}`}>Agent run {shortId(r.id)} ({r.state})</option>)}
          </optgroup>
        ))}
      </select>
      <label htmlFor="an-question">Question</label>
      <textarea id="an-question" required maxLength={1000} rows={3} value={question} onChange={(e) => { setQuestion(e.target.value); setKey(crypto.randomUUID()); }} />
      <div className="an-chips" role="group" aria-label="Example questions">
        {EXAMPLE_QUESTIONS.map((q) => <button type="button" key={q} onClick={() => { setQuestion(q); setKey(crypto.randomUUID()); }}>{q}</button>)}
      </div>
      <p className="muted">The analyst reads evidence of this scope only, up to the moment you start, through the governed gateway. Sanitized evidence and your question are sent to the configured model provider.</p>
      <div className="row">
        <button className="primary" disabled={start.isPending || !target || !question.trim()}>Start investigation</button>
      </div>
      {err && <p className="err" role="alert">{err.title}. {err.detail}</p>}
    </form>
  );
}

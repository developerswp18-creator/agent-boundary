"use client";

import { useMemo, useState, type FormEvent } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { describeError } from "@/lib/errors";
import { formatTime, shortId } from "@/lib/format";
import { Empty, ErrorBox, Loading } from "@/components/ui";
import type { AgentRun, TaskChoice } from "./model";

/** Start a run on one of the caller's active tasks. The task's grant and the active policy
 *  decide every tool call; this form grants nothing. */
export function StartRun({ onStarted }: { onStarted: (run: AgentRun) => void }) {
  const tasks = useQuery({ queryKey: ["agent-tasks"], queryFn: () => api<TaskChoice[]>("/v1/agent-runs/tasks"), refetchInterval: 5000 });
  const [taskId, setTaskId] = useState("");
  const [objective, setObjective] = useState("");
  // One key per intended start, so a retried submit cannot start a second run.
  const [key, setKey] = useState(() => crypto.randomUUID());
  const chosen = useMemo(() => tasks.data?.find((t) => t.task_id === taskId), [tasks.data, taskId]);
  const start = useMutation({
    mutationFn: () => api<AgentRun>("/v1/agent-runs", { json: { task_id: taskId, objective }, headers: { "Idempotency-Key": key } }),
    onSuccess: (run) => { setKey(crypto.randomUUID()); setObjective(""); onStarted(run); },
  });

  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    start.mutate();
  }

  if (tasks.isLoading) return <Loading what="your active tasks" />;
  if (tasks.error) return <ErrorBox error={tasks.error} retry={() => void tasks.refetch()} />;
  if (!tasks.data?.length) return <Empty>You have no active tasks. Issue a task first; the agent can only act within a task's grant and budget.</Empty>;
  const err = start.error ? describeError(start.error) : null;
  return (
    <form className="card" onSubmit={submit} aria-label="Start an agent run">
      <label htmlFor="ag-task">Task</label>
      <select id="ag-task" required value={taskId} onChange={(e) => { setTaskId(e.target.value); setKey(crypto.randomUUID()); }}>
        <option value="" disabled>Select one of your active tasks</option>
        {tasks.data.map((t) => (
          <option key={t.task_id} value={t.task_id} disabled={t.has_live_run}>
            {shortId(t.task_id)} · {t.agent} · {t.remaining}/{t.budget} calls left{t.has_live_run ? " · run in progress" : ""}
          </option>
        ))}
      </select>
      {chosen && (
        <div className="muted" data-testid="agent-task-summary">
          <p style={{ margin: "0.4rem 0 0" }}>Task objective: {chosen.objective}. Expires {formatTime(chosen.expires_at)}.</p>
          <ul className="ag-tools" aria-label="Tools the agent will be offered">
            {chosen.tools.map((t) => <li key={t.name} className={t.available ? "" : "ag-off"} title={t.available ? t.description ?? "" : `not offered: ${t.status}`}>{t.name}</li>)}
          </ul>
        </div>
      )}
      <label htmlFor="ag-objective">Objective for the agent</label>
      <textarea id="ag-objective" required maxLength={2000} rows={3} value={objective} onChange={(e) => setObjective(e.target.value)} placeholder="Read /public/README.txt and summarize it" />
      <p className="muted">The objective is sent to the configured model provider. Do not include secrets or personal data.</p>
      <div className="row">
        <button className="primary" disabled={start.isPending || !taskId || !objective.trim()}>Start run</button>
      </div>
      {err && <p className="err" role="alert">{err.title}. {err.detail}</p>}
    </form>
  );
}

"use client";

import Link from "next/link";
import { use } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { formatDurationUs, formatTime } from "@/lib/format";
import { Badge, ErrorBox, Json, Loading, stateTone } from "@/components/ui";
import { orNa } from "@/lib/operationMetrics";

type Decision = {
  phase: string;
  outcome: string;
  reasons: { code: string; rule_id: string | null }[];
  input: unknown;
  policy_version_id: string | null;
  ir_hash: string | null;
  evaluator_version: string;
};
type Call = {
  id: string; task_id: string; seq: number; tool: string; arguments: unknown; args_hash: string | null;
  state: string; error_code: string | null; result_hash: string | null; result_bytes: number | null;
  duration_us: number | null; created_at: string; trace_id: string; decisions: Decision[];
  evidence: { first_seq: number | null; last_seq: number | null };
};
type Reeval = { decisions: { phase: string; recorded: string; recomputed: string | null; reproduced: boolean | null; note?: string }[] };

export default function CallPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const call = useQuery({ queryKey: ["call", id], queryFn: () => api<Call>(`/v1/calls/${id}`) });
  const reeval = useMutation({ mutationFn: () => api<Reeval>(`/v1/calls/${id}/re-evaluate`, { method: "POST" }) });
  if (call.isLoading) return <Loading what="call" />;
  if (call.error) return <ErrorBox error={call.error} />;
  const c = call.data!;
  return (
    <>
      <h1>{c.tool} <Badge tone={stateTone(c.state)}>{c.state}</Badge></h1>
      <p className="muted">
        Task <Link href={`/app/tasks/${c.task_id}`} className="mono">{c.task_id.slice(0, 8)}</Link> · call #{c.seq} · {formatTime(c.created_at)} · {formatDurationUs(c.duration_us)} · trace <span className="mono">{c.trace_id}</span>
      </p>
      {c.error_code && <p>Error code returned to the agent: <span className="mono">{c.error_code}</span></p>}
      <h2>Normalized arguments</h2>
      <Json value={c.arguments} />
      <p className="mono muted">args hash {c.args_hash ?? "n/a"}{c.result_hash ? ` · result hash ${c.result_hash} (${c.result_bytes} bytes)` : ""}</p>
      <h2>Decisions</h2>
      {c.decisions.length === 0 && <p className="muted">Rejected before policy evaluation. See the event timeline for the reason.</p>}
      {c.decisions.map((d) => (
        <div className="card" key={d.phase} style={{ marginBottom: "0.8rem" }}>
          <strong>{d.phase === "pre" ? "Before execution" : "After execution"}:</strong> <Badge tone={stateTone(d.outcome)}>{d.outcome}</Badge>
          <ul>{d.reasons.map((r, i) => <li key={i}><span className="mono">{r.code}</span>{r.rule_id ? <> via rule <span className="mono">{r.rule_id}</span></> : null}</li>)}</ul>
          <p className="mono muted">policy <span data-testid="decision-policy">{orNa(d.policy_version_id)}</span> · ir <span data-testid="decision-ir">{orNa(d.ir_hash, 16)}</span> · evaluator {d.evaluator_version}</p>
          <details><summary>Decision input (stored)</summary><Json value={d.input} /></details>
        </div>
      ))}
      <h2>Evidence</h2>
      <p>Events for this call occupy ledger sequence {c.evidence.first_seq ?? "n/a"} to {c.evidence.last_seq ?? "n/a"}. <Link href="/app/evidence">Export and verify</Link>.</p>
      <button onClick={() => reeval.mutate()} disabled={reeval.isPending}>Re-evaluate stored decision input</button>
      {reeval.error && !reeval.isPending && <ErrorBox error={reeval.error} retry={() => reeval.mutate()} />}
      {reeval.data && (
        <ul data-testid="reeval">{reeval.data.decisions.map((d) => (
          <li key={d.phase}>{d.phase}: recorded <span className="mono">{d.recorded}</span>, recomputed <span className="mono">{d.recomputed ?? "n/a"}</span> {d.reproduced === true ? "(reproduced)" : d.reproduced === false ? "(DIVERGED)" : `(${d.note ?? "not applicable"})`}</li>))}</ul>
      )}
    </>
  );
}

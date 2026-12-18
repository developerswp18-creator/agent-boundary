"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type Approval } from "@/lib/api";
import { can } from "@/lib/access";
import { explain, formatRemaining, isOpen, remaining } from "@/lib/approvals";
import { describeError } from "@/lib/errors";
import { formatTime, shortId } from "@/lib/format";
import { Badge, Empty, ErrorBox, Json, Loading, stateTone } from "@/components/ui";
import { useSession } from "../layout";

function useNow(ms = 1000): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => { const t = setInterval(() => setNow(Date.now()), ms); return () => clearInterval(t); }, [ms]);
  return now;
}

export default function Approvals() {
  const me = useSession();
  const qc = useQueryClient();
  const now = useNow();
  const [openId, setOpenId] = useState<string | null>(null);
  const [note, setNote] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const list = useQuery({ queryKey: ["approvals"], queryFn: () => api<Approval[]>("/v1/approvals"), refetchInterval: 2500 });
  const decide = useMutation({
    mutationFn: (v: { id: string; decision: "approve" | "reject" }) => api(`/v1/approvals/${v.id}/decision`, { json: { decision: v.decision, note } }),
    onSuccess: (_r, v) => { setNotice(v.decision === "approve" ? "Approved. The agent may retry the same call once." : "Rejected. Nothing was run."); setOpenId(null); setNote(""); void qc.invalidateQueries({ queryKey: ["approvals"] }); },
    onError: (e) => {
      const d = describeError(e);
      // A conflict means someone else decided first or it expired: show current state, not a stale form.
      if (d.kind === "conflict") { setNotice(d.detail); void qc.invalidateQueries({ queryKey: ["approvals"] }); }
    },
  });
  const canDecide = can(me, ["POST", "/v1/approvals/{approval_id}/decision"]);
  const fetchedAt = list.dataUpdatedAt || now;

  if (list.isLoading) return <Loading what="approvals" />;
  if (list.error) return <ErrorBox error={list.error} retry={() => void list.refetch()} />;
  const all = list.data ?? [];
  const pending = all.filter(isOpen);
  const history = all.filter((a) => !isOpen(a));
  const open = all.find((a) => a.id === openId) ?? null;
  const stale = open !== null && !isOpen(open);
  const err = decide.error ? describeError(decide.error) : null;

  return (
    <>
      <h1>Approvals</h1>
      <p className="muted">An approval applies to exactly the arguments shown, for one retry of the same call, until it expires. Changing any argument, or losing the task&apos;s authority, makes it unusable.</p>
      {notice && <p role="status" data-testid="approval-notice" className="card">{notice} <button onClick={() => setNotice(null)}>Dismiss</button></p>}
      <h2>Pending ({pending.length})</h2>
      {pending.length === 0 ? <Empty>Nothing is waiting for a decision. New requests appear here within a few seconds.</Empty> : (
        <div className="table-wrap"><table aria-label="Pending approvals"><thead><tr><th>Approval</th><th>Agent</th><th>Task</th><th>Tool</th><th>Rule</th><th>Requested</th><th>Time left</th><th><span className="sr">Actions</span></th></tr></thead>
          <tbody>{pending.map((a) => {
            const left = remaining(a, fetchedAt, now);
            return (
              <tr key={a.id} data-testid="approval-row"><td className="mono">{shortId(a.id)}</td><td className="wrap">{a.agent ?? ""}</td>
                <td className="mono"><Link href={`/app/tasks/${a.task_id}`}>{shortId(a.task_id)}</Link></td><td className="wrap">{a.tool}</td><td className="mono">{a.rule_ids.join(", ")}</td>
                <td className="mono">{formatTime(a.requested_at)}</td><td>{formatRemaining(left)}</td>
                <td><button aria-label={`Review approval ${shortId(a.id)}`} onClick={() => { setOpenId(a.id); setNotice(null); decide.reset(); }}>Review</button></td></tr>
            );
          })}</tbody></table></div>
      )}
      {open && (
        <section className="card" aria-label="Review approval" style={{ marginTop: "1rem" }}>
          <h2 style={{ marginTop: 0 }}>Review {shortId(open.id)}</h2>
          <dl className="kv">
            <dt>Agent</dt><dd className="wrap">{open.agent ?? "unknown"}</dd>
            <dt>Task</dt><dd><Link href={`/app/tasks/${open.task_id}`} className="mono">{shortId(open.task_id)}</Link> {open.task_state && <Badge tone={stateTone(open.task_state)}>{open.task_state}</Badge>}</dd>
            <dt>Call</dt><dd><Link href={`/app/calls/${open.origin_call_id}`} className="mono">{shortId(open.origin_call_id)}</Link></dd>
            <dt>Tool</dt><dd className="wrap">{open.tool}</dd>
            <dt>Policy decision</dt><dd>{open.policy_decision?.outcome ?? "require_approval"} by rule <span className="mono">{open.rule_ids.join(", ")}</span></dd>
            <dt>Requested</dt><dd className="mono">{formatTime(open.requested_at)}</dd>
            <dt>Expires</dt><dd className="mono">{formatTime(open.expires_at)} ({formatRemaining(remaining(open, fetchedAt, now)) || "n/a"})</dd>
          </dl>
          <p className="muted">Exact normalized arguments the agent asked to run (shown as data, never interpreted):</p>
          <Json value={open.arguments} />
          {stale ? <p role="alert" className="err">This request is no longer pending ({open.state}). {explain(open)} <button onClick={() => setOpenId(null)}>Close</button></p> : canDecide ? (
            <>
              <label htmlFor="note">Note (required to reject)</label>
              <input id="note" value={note} onChange={(e) => setNote(e.target.value)} maxLength={1000} />
              <div className="row" style={{ marginTop: "0.8rem" }}>
                <button className="primary" disabled={decide.isPending} onClick={() => decide.mutate({ id: open.id, decision: "approve" })}>{decide.isPending ? "Submitting…" : "Approve this exact call"}</button>
                <button className="danger" disabled={decide.isPending || !note.trim()} aria-describedby={!note.trim() ? "reject-why" : undefined} onClick={() => decide.mutate({ id: open.id, decision: "reject" })}>Reject</button>
                <button onClick={() => setOpenId(null)}>Close</button>
              </div>
              {!note.trim() && <p id="reject-why" className="muted">Enter a note to enable Reject.</p>}
              {err && <p className="err" role="alert">{err.title}. {err.detail}</p>}
            </>
          ) : <p className="muted">Your role can read approvals but cannot decide them.</p>}
        </section>
      )}
      <h2>History ({history.length})</h2>
      {history.length === 0 ? <Empty>No approvals have been decided or expired yet.</Empty> : (
        <div className="table-wrap"><table aria-label="Approval history"><thead><tr><th>Approval</th><th>Agent</th><th>Task</th><th>Call</th><th>Tool</th><th>State</th><th>Decided by</th><th>Decided</th><th>Note</th></tr></thead>
          <tbody>{history.map((a) => (
            <tr key={a.id}><td className="mono">{shortId(a.id)}</td><td className="wrap">{a.agent ?? ""}</td>
              <td className="mono"><Link href={`/app/tasks/${a.task_id}`}>{shortId(a.task_id)}</Link></td>
              <td className="mono"><Link href={`/app/calls/${a.origin_call_id}`}>{shortId(a.origin_call_id)}</Link></td>
              <td className="wrap">{a.tool}</td>
              <td><Badge tone={stateTone(a.state)}>{a.state}</Badge><div className="muted" style={{ fontSize: "0.8rem", maxWidth: "18rem" }}>{explain(a)}</div></td>
              <td className="wrap">{a.decided_by_username ?? (a.decided_by ? shortId(a.decided_by) : "")}</td>
              <td className="mono">{a.decided_at ? formatTime(a.decided_at) : ""}</td><td className="wrap">{a.note}</td></tr>))}</tbody></table></div>
      )}
    </>
  );
}

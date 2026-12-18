"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, type Approval } from "@/lib/api";
import { formatTime, shortId } from "@/lib/format";
import { Badge, Empty, ErrorBox, Json, Loading, stateTone } from "@/components/ui";
import { useSession } from "../layout";

export default function Approvals() {
  const me = useSession();
  const qc = useQueryClient();
  const [open, setOpen] = useState<Approval | null>(null);
  const [note, setNote] = useState("");
  const list = useQuery({ queryKey: ["approvals"], queryFn: () => api<Approval[]>("/v1/approvals"), refetchInterval: 2500 });
  const decide = useMutation({
    mutationFn: (v: { id: string; decision: "approve" | "reject" }) => api(`/v1/approvals/${v.id}/decision`, { json: { decision: v.decision, note } }),
    onSuccess: () => { setOpen(null); setNote(""); void qc.invalidateQueries({ queryKey: ["approvals"] }); },
  });
  const canDecide = me.roles.includes("approver");
  if (list.isLoading) return <Loading what="approvals" />;
  if (list.error) return <ErrorBox error={list.error} retry={() => void list.refetch()} />;
  const pending = list.data?.filter((a) => a.state === "pending") ?? [];
  return (
    <>
      <h1>Approvals</h1>
      <p className="muted">An approval applies to exactly the arguments shown, for one retry of the same call, until it expires.</p>
      <h2>Pending ({pending.length})</h2>
      {pending.length === 0 ? <Empty>Nothing is waiting for a decision.</Empty> : (
        <div className="table-wrap"><table aria-label="Pending approvals"><thead><tr><th>Approval</th><th>Tool</th><th>Rule</th><th>Requested</th><th>Expires</th><th /></tr></thead>
          <tbody>{pending.map((a) => (
            <tr key={a.id} data-testid="approval-row"><td className="mono">{shortId(a.id)}</td><td>{a.tool}</td><td className="mono">{a.rule_ids.join(", ")}</td>
              <td className="mono">{formatTime(a.requested_at)}</td><td className="mono">{formatTime(a.expires_at)}</td>
              <td><button onClick={() => setOpen(a)}>Review</button></td></tr>))}</tbody></table></div>
      )}
      {open && (
        <section className="card" aria-label="Review approval" style={{ marginTop: "1rem" }}>
          <h2 style={{ marginTop: 0 }}>Review {shortId(open.id)}</h2>
          <p>Tool <strong>{open.tool}</strong> for task <span className="mono">{shortId(open.task_id)}</span>, required by rule <span className="mono">{open.rule_ids.join(", ")}</span>.</p>
          <p className="muted">Exact normalized arguments the agent asked to run:</p>
          <Json value={open.arguments} />
          {canDecide ? (
            <>
              <label htmlFor="note">Note (required to reject)</label>
              <input id="note" value={note} onChange={(e) => setNote(e.target.value)} maxLength={1000} />
              <div className="row" style={{ marginTop: "0.8rem" }}>
                <button className="primary" disabled={decide.isPending} onClick={() => decide.mutate({ id: open.id, decision: "approve" })}>Approve this exact call</button>
                <button className="danger" disabled={decide.isPending || !note.trim()} onClick={() => decide.mutate({ id: open.id, decision: "reject" })}>Reject</button>
                <button onClick={() => setOpen(null)}>Close</button>
              </div>
              {decide.error && <p className="err" role="alert">{decide.error instanceof Error ? decide.error.message : "failed"}</p>}
            </>
          ) : <p className="muted">Your role cannot decide approvals.</p>}
        </section>
      )}
      <h2>History</h2>
      {(list.data?.length ?? 0) === 0 ? <Empty>No approvals yet.</Empty> : (
        <div className="table-wrap"><table aria-label="Approval history"><thead><tr><th>Approval</th><th>Tool</th><th>State</th><th>Decided</th><th>Note</th></tr></thead>
          <tbody>{list.data?.map((a) => (<tr key={a.id}><td className="mono">{shortId(a.id)}</td><td>{a.tool}</td><td><Badge tone={stateTone(a.state)}>{a.state}</Badge></td><td className="mono">{a.decided_by ? shortId(a.decided_by) : ""}</td><td>{a.note}</td></tr>))}</tbody></table></div>
      )}
    </>
  );
}

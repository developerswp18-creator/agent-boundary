"use client";

import Link from "next/link";
import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { Empty, ErrorBox, Loading } from "@/components/ui";
import { formatTime } from "@/lib/format";
import { can } from "@/lib/access";
import { describeError } from "@/lib/errors";
import { useSession } from "../layout";

type Status = {
  ledger_id: string; length: number; head_hash: string; pending_unsigned_events: number;
  last_checkpoint: { seq_through: number; key_id: string; created_at: string } | null;
  public_key: string; key_id: string; limits: string;
};

export default function Evidence() {
  const me = useSession();
  const canExport = can(me, ["POST", "/v1/evidence/exports"]);
  const st = useQuery({ queryKey: ["evidence"], queryFn: () => api<Status>("/v1/evidence/status"), refetchInterval: 4000 });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  async function exportBundle() {
    setBusy(true);
    setErr(null);
    try {
      const blob = await api<Blob>("/v1/evidence/exports", { json: {} });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "evidence-bundle.zip";
      a.click();
      setTimeout(() => URL.revokeObjectURL(url), 60_000); // revoking at once can cancel the download
    } catch (e) {
      setErr(`${describeError(e).title}. ${describeError(e).detail}`);
    } finally {
      setBusy(false);
    }
  }

  if (st.isLoading) return <Loading what="evidence status" />;
  if (st.error) return <ErrorBox error={st.error} retry={() => void st.refetch()} />;
  const s = st.data!;
  return (
    <>
      <h1>Evidence</h1>
      <div className="card" role="note">
        <strong>What this proves and what it does not.</strong>
        <p style={{ margin: "0.4rem 0 0" }}>{s.limits}</p>
      </div>
      <h2>Ledger</h2>
      <div className="table-wrap"><table aria-label="Ledger status"><tbody>
        <tr><th>Length</th><td className="mono">{s.length}</td></tr>
        <tr><th>Head hash</th><td className="mono">{s.head_hash}</td></tr>
        <tr><th>Last checkpoint</th><td className="mono">{s.last_checkpoint ? `seq ${s.last_checkpoint.seq_through} by key ${s.last_checkpoint.key_id}, ${formatTime(s.last_checkpoint.created_at)}` : "none yet"}</td></tr>
        <tr><th>Events after last checkpoint (chained, unsigned)</th><td className="mono">{s.pending_unsigned_events}</td></tr>
        <tr><th>Signing public key (hex)</th><td className="mono">{s.public_key}</td></tr>
      </tbody></table></div>
      {s.length === 0 && <Empty>The ledger is empty.</Empty>}
      <h2>Export</h2>
      {s.length > 0 && (
        <>
          {canExport ? <button className="primary" onClick={() => void exportBundle()} disabled={busy}>{busy ? "Exporting…" : "Export full ledger bundle"}</button> : <p className="muted" data-testid="export-denied">Exporting evidence needs the auditor or admin role. You can still read the ledger status above.</p>}
          {err && <p className="err" role="alert">{err}</p>}
          <p className="muted">Verify offline with the standalone tool, using a public key you obtained out of band (not from the bundle):</p>
          <pre>ab-verify evidence-bundle.zip --trusted-key {s.public_key}</pre>
          <p className="muted">The key shown above comes from this service. To check it independently, compare it with a copy you stored earlier.</p>
        </>
      )}
      <h2>Verify</h2>
      <p><Link href="/app/evidence/verify">Verify a bundle in this browser</Link>. The file is checked locally and is not uploaded.</p>
    </>
  );
}

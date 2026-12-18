"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { Badge, Empty, ErrorBox, Json, Loading, stateTone } from "@/components/ui";
import { can } from "@/lib/access";
import { describeError } from "@/lib/errors";
import { useSession } from "../layout";

type Tool = {
  upstream: string; tool: string; status: string; pinned_hash: string | null; observed_hash: string;
  pinned_description: string | null; observed_description: string | null; drifted: boolean;
  pinned_schema: unknown; observed_schema: unknown;
};
type Registry = { health: Record<string, { state: string; error: string | null }>; tools: Tool[] };

export default function RegistryPage() {
  const me = useSession();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["registry"], queryFn: () => api<Registry>("/v1/upstreams"), refetchInterval: 4000 });
  const [open, setOpen] = useState<Tool | null>(null);
  const [description, setDescription] = useState("");
  const [ack, setAck] = useState(false);
  const isAdmin = can(me, ["POST", "/v1/upstreams"]);
  const pin = useMutation({
    mutationFn: (t: Tool) => api(`/v1/upstreams/tools/${t.tool}/pin`, { json: { description, schema_hash: t.observed_hash, acknowledge_change: ack } }),
    onSuccess: () => { setOpen(null); setAck(false); void qc.invalidateQueries({ queryKey: ["registry"] }); },
  });
  if (q.isLoading) return <Loading what="upstream registry" />;
  if (q.error) return <ErrorBox error={q.error} retry={() => void q.refetch()} />;
  const reg = q.data!;
  const needsAck = (t: Tool) => t.status === "quarantined" || t.drifted;

  return (
    <>
      <h1>Upstream registry</h1>
      <p className="muted">Agents only see tools whose schema an administrator has reviewed and pinned. A changed schema quarantines the tool until it is reviewed again.</p>
      <h2>Upstreams</h2>
      {Object.keys(reg.health).length === 0 ? <Empty>No upstream is registered.</Empty> : (
        <div className="table-wrap"><table aria-label="Upstreams"><thead><tr><th>Name</th><th>Connection</th><th>Last error</th></tr></thead>
          <tbody>{Object.entries(reg.health).map(([n, h]) => <tr key={n}><td>{n}</td><td><Badge tone={stateTone(h.state)}>{h.state}</Badge></td><td className="mono">{h.error ?? ""}</td></tr>)}</tbody></table></div>
      )}
      <h2>Tools</h2>
      {reg.tools.length === 0 ? <Empty>No tools discovered yet.</Empty> : (
        <div className="table-wrap"><table aria-label="Tools"><thead><tr><th>Tool</th><th>Status</th><th>Pinned hash</th><th>Observed hash</th><th /></tr></thead>
          <tbody>{reg.tools.map((t) => (
            <tr key={t.tool}><td>{t.tool}</td><td><Badge tone={stateTone(t.status)}>{t.status}</Badge>{t.drifted && <> <Badge tone="alert">schema changed</Badge></>}</td>
              <td className="mono">{t.pinned_hash?.slice(0, 12) ?? "none"}</td><td className="mono">{t.observed_hash.slice(0, 12)}</td>
              <td>{isAdmin && !(t.status === "active" && !t.drifted) && <button onClick={() => { setOpen(t); setDescription(t.pinned_description ?? ""); setAck(false); }}>Review</button>}</td></tr>))}</tbody></table></div>
      )}
      {open && (
        <section className="card" aria-label={`Review ${open.tool}`} style={{ marginTop: "1rem" }}>
          <h2 style={{ marginTop: 0 }}>Review {open.tool}</h2>
          {needsAck(open) && <p className="err" role="alert">The schema differs from the one that was pinned. Agents cannot use this tool until you pin the new schema.</p>}
          <h3>Observed schema (from the upstream, untrusted until pinned)</h3>
          <Json value={open.observed_schema} />
          {open.pinned_schema !== null && <><h3>Currently pinned schema</h3><Json value={open.pinned_schema} /></>}
          <p className="muted">The description agents see is the one you write here. The upstream&apos;s own text is shown for reference only: <em>{open.observed_description ?? "none"}</em></p>
          <label htmlFor="desc">Description shown to agents</label>
          <textarea id="desc" style={{ minHeight: "5rem" }} value={description} onChange={(e) => setDescription(e.target.value)} maxLength={1000} />
          {needsAck(open) && (
            <label style={{ display: "flex", gap: "0.5rem", alignItems: "center" }}>
              <input type="checkbox" style={{ width: "auto" }} checked={ack} onChange={(e) => setAck(e.target.checked)} />
              I reviewed the schema change and accept it for agents
            </label>
          )}
          <div className="row" style={{ marginTop: "0.8rem" }}>
            <button className="primary" disabled={!description.trim() || (needsAck(open) && !ack) || pin.isPending} onClick={() => pin.mutate(open)}>Pin reviewed schema {open.observed_hash.slice(0, 12)}</button>
            <button onClick={() => setOpen(null)}>Close</button>
          </div>
          {pin.error && <p className="err" role="alert">{describeError(pin.error).title}. {describeError(pin.error).detail}</p>}
        </section>
      )}
    </>
  );
}

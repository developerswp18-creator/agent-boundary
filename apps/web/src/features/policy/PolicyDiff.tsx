"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { JsonDiffEditor } from "@/components/monaco";
import { ErrorBox, Loading } from "@/components/ui";
import { api } from "@/lib/api";
import { pretty } from "@/lib/policyEditor";

type Version = { id: string; key: string; version: number };

async function readVersion(version: Version) {
  const saved = await api<{ document: unknown }>(`/v1/policies/${version.id}`);
  if (!saved || !("document" in saved)) throw new Error("The saved document is unavailable.");
  return pretty(saved.document);
}

function Comparison({ base, target }: { base: Version; target: Version }) {
  const pair = useQuery({
    queryKey: ["operations-policy-diff", base.id, target.id],
    queryFn: () => Promise.all([readVersion(base), readVersion(target)]),
    staleTime: 0,
    retry: false,
  });
  if (pair.error) return <ErrorBox error={pair.error} retry={() => void pair.refetch()} />;
  if (!pair.data || pair.isFetching) return <Loading what="saved documents" />;
  const [original, modified] = pair.data;
  const title = `${target.key} · v${base.version} to v${target.version}`;
  return (
    <section data-testid="policy-diff" aria-label="Saved version comparison" style={{ minWidth: 0 }}>
      <p className="wrap" role="status">{title} — {original === modified ? "Identical documents" : "Documents differ"}</p>
      <JsonDiffEditor original={original} modified={modified} ariaLabel={title} />
      <details>
        <summary>Read both saved documents as text</summary>
        <h3>Original · v{base.version}</h3><pre className="wrap">{original}</pre>
        <h3>Selected · v{target.version}</h3><pre className="wrap">{modified}</pre>
      </details>
    </section>
  );
}

export function PolicyDiff({ versions, target }: { versions: Version[]; target: Version }) {
  const [baseId, setBaseId] = useState("");
  const choices = versions.filter((v) => v.key === target.key && v.id !== target.id)
    .sort((a, b) => b.version - a.version);
  const base = choices.find((v) => v.id === baseId);
  if (!choices.length) return <p className="muted">No other saved version of this policy.</p>;
  return (
    <div style={{ marginTop: "1rem" }}>
      <label htmlFor="compare-policy">Compare with another saved version</label>
      <select id="compare-policy" value={base?.id ?? ""} onChange={(e) => setBaseId(e.target.value)}>
        <option value="">Choose a version</option>
        {choices.map((v) => <option key={v.id} value={v.id}>Version {v.version}</option>)}
      </select>
      {base && <Comparison base={base} target={target} />}
    </div>
  );
}

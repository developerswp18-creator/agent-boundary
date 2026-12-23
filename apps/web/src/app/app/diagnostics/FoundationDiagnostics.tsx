"use client";

import { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { unzipSync } from "fflate";
import { api } from "@/lib/api";
import { can } from "@/lib/access";
import { useSession } from "@/lib/session";
import { describeError } from "@/lib/errors";
import { detectWebCrypto, sha256Hex, type WebCryptoSupport } from "@/lib/webcrypto";
import { JsonDiffEditor, JsonEditor } from "@/components/monaco";
import { ErrorBox, Loading } from "@/components/ui";

const SAMPLE = JSON.stringify({ schema: 1, name: "diagnostics", rules: [{ id: "R1", effect: "deny", tools: ["*"], extra_field: true }] }, null, 2);
const VALID = JSON.stringify({ schema: 1, name: "ok", rules: [] }, null, 2);
const DIFF_A = JSON.stringify({ schema: 1, name: "v1", rules: [] }, null, 2);
const DIFF_B = JSON.stringify({ schema: 1, name: "v2", rules: [{ id: "R1", effect: "deny", tools: ["*"] }] }, null, 2);

type Marker = { message: string; startLineNumber: number; severity: number };
type BundleCheck = { files: { name: string; bytes: number; expected: string; actual: string; ok: boolean }[]; ok: boolean };

export function FoundationDiagnostics() {
  const me = useSession();
  const schema = useQuery({ queryKey: ["policy-schema"], queryFn: () => api<object>("/v1/policies/schema"), staleTime: Infinity });
  const [text, setText] = useState(SAMPLE);
  const [markers, setMarkers] = useState<Marker[] | null>(null);
  const [wc, setWc] = useState<WebCryptoSupport | null>(null);
  const [bundle, setBundle] = useState<BundleCheck | null>(null);
  const [bundleError, setBundleError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => { void detectWebCrypto().then(setWc); }, []);
  const binding = useMemo(() => (schema.data ? { uri: "urn:agent-boundary:policy-document:v1", schema: schema.data, fileMatch: ["inmemory://diagnostics/policy.json"] } : undefined), [schema.data]);

  async function checkBundle() {
    setBusy(true);
    setBundleError(null);
    try {
      const blob = await api<Blob>("/v1/evidence/exports", { json: {} });
      const files = unzipSync(new Uint8Array(await blob.arrayBuffer()));
      const manifest = JSON.parse(new TextDecoder().decode(files["manifest.json"])) as { files: Record<string, string> };
      const rows = await Promise.all(Object.entries(manifest.files).map(async ([name, expected]) => {
        const data = files[name];
        const actual = data ? await sha256Hex(new Uint8Array(data)) : "(missing)";
        return { name, bytes: data?.length ?? 0, expected, actual, ok: actual === expected };
      }));
      setBundle({ files: rows, ok: rows.length > 0 && rows.every((r) => r.ok) });
    } catch (e) {
      setBundleError(`${describeError(e).title}. ${describeError(e).detail}`);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <h1>Front-end foundation diagnostics</h1>
      <p className="muted">Checks shared infrastructure against the real API. Enabled only when the web server runs with AB_DIAGNOSTICS=1.</p>

      <h2>Policy schema in Monaco</h2>
      {schema.isLoading ? <Loading what="policy schema" /> : schema.error ? <ErrorBox error={schema.error} /> : (
        <>
          <div data-testid="monaco-json"><JsonEditor path="inmemory://diagnostics/policy.json" value={text} onChange={setText} schema={binding} ariaLabel="Diagnostics policy document" height="14rem" onMarkers={setMarkers} /></div>
          <div className="row" style={{ marginTop: "0.5rem" }}>
            <button onClick={() => setText(VALID)}>Load a valid document</button>
            <span className="muted">Characters in editor: <span data-testid="monaco-length">{text.length}</span></span>
          </div>
          <p role="status" data-testid="monaco-markers-count">{markers === null ? "Waiting for validation" : `${markers.length} marker(s)`}</p>
          <ul data-testid="monaco-markers">{(markers ?? []).map((m, i) => <li key={i}>line {m.startLineNumber}: {m.message}</li>)}</ul>
        </>
      )}

      <h2>Diff editor</h2>
      <div data-testid="monaco-diff"><JsonDiffEditor original={DIFF_A} modified={DIFF_B} ariaLabel="Diagnostics diff" height="12rem" /></div>

      <h2>WebCrypto</h2>
      {wc === null ? <Loading what="WebCrypto checks" /> : (
        <dl className="kv" data-testid="webcrypto">
          <dt>Secure context</dt><dd data-testid="wc-secure">{String(wc.secureContext)}</dd>
          <dt>SHA-256</dt><dd data-testid="wc-sha256">{String(wc.sha256)}</dd>
          <dt>Ed25519 (RFC 8032 vector)</dt><dd data-testid="wc-ed25519">{String(wc.ed25519)}</dd>
          {wc.errors.length > 0 && <><dt>Errors</dt><dd>{wc.errors.join("; ")}</dd></>}
        </dl>
      )}

      <h2>Evidence bundle reading (fflate and SHA-256)</h2>
      {can(me, ["POST", "/v1/evidence/exports"]) ? (
        <>
          <p className="muted">Exports a real bundle (this appends an evidence.exported event), unzips it in the browser and compares each file's SHA-256 with manifest.json. It does not verify the hash chain or signatures.</p>
          <button onClick={() => void checkBundle()} disabled={busy}>{busy ? "Checking…" : "Check an exported bundle"}</button>
          {bundleError && <p className="err" role="alert">{bundleError}</p>}
          {bundle && (
            <>
              <p role="status" data-testid="bundle-result">{bundle.ok ? "All files match manifest.json" : "Mismatch"}</p>
              <div className="table-wrap"><table aria-label="Bundle files"><thead><tr><th>File</th><th>Bytes</th><th>Match</th></tr></thead>
                <tbody>{bundle.files.map((f) => <tr key={f.name}><td className="mono">{f.name}</td><td>{f.bytes}</td><td>{f.ok ? "yes" : `no (${f.actual.slice(0, 12)})`}</td></tr>)}</tbody></table></div>
            </>
          )}
        </>
      ) : <p className="muted">Exporting needs the auditor or admin role.</p>}
    </>
  );
}

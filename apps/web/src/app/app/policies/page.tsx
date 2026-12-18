"use client";

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { PolicyComposer } from "@/components/PolicyComposer";
import { Badge, Empty, ErrorBox, Json, Loading, stateTone } from "@/components/ui";
import { useSession } from "../layout";

type Version = { id: string; key: string; version: number; status: string; ir_hash: string | null; created_at: string };
type Issue = { pointer: string; message: string };
type Finding = { code: string; severity: string; rule_ids: string[]; message: string };

export default function Policies() {
  const me = useSession();
  const qc = useQueryClient();
  const list = useQuery({ queryKey: ["policies"], queryFn: () => api<Version[]>("/v1/policies"), refetchInterval: 4000 });
  const [text, setText] = useState('{\n  "schema": 1,\n  "name": "my-policy",\n  "rules": []\n}');
  const [key, setKey] = useState("default");
  const [selected, setSelected] = useState<string | null>(null);
  const [out, setOut] = useState<unknown>(null);
  const [requireTests, setRequireTests] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const author = me.roles.includes("policy_author");
  const publisher = me.roles.includes("policy_publisher");

  const act = useMutation({
    mutationFn: async (fn: () => Promise<unknown>) => fn(),
    onSuccess: (r) => { setOut(r); setErr(null); void qc.invalidateQueries({ queryKey: ["policies"] }); },
    onError: (e) => setErr(e instanceof Error ? e.message : "failed"),
  });
  const parse = (): unknown => { try { return JSON.parse(text) as unknown; } catch { throw new Error("The editor does not contain valid JSON."); } };

  return (
    <>
      <h1>Policies</h1>
      <p className="muted">Policies are typed, versioned and immutable once published. Evaluation is deterministic and never delegated to a model.</p>
      {list.isLoading ? <Loading what="policy versions" /> : list.error ? <ErrorBox error={list.error} /> : list.data?.length === 0 ? <Empty>No policy has been created. Tasks cannot be issued until one is active.</Empty> : (
        <div className="table-wrap"><table aria-label="Policy versions"><thead><tr><th>Key</th><th>Version</th><th>Status</th><th>IR hash</th><th /></tr></thead>
          <tbody>{list.data?.map((v) => (
            <tr key={v.id}><td>{v.key}</td><td>{v.version}</td><td><Badge tone={stateTone(v.status)}>{v.status}</Badge></td><td className="mono">{v.ir_hash?.slice(0, 16) ?? ""}</td>
              <td><button onClick={() => setSelected(v.id)}>Select</button></td></tr>))}</tbody></table></div>
      )}
      {selected && (
        <div className="card" style={{ marginTop: "1rem" }}>
          <strong>Selected version</strong> <span className="mono">{selected.slice(0, 8)}</span>
          <div className="row" style={{ marginTop: "0.6rem" }}>
            <button onClick={() => act.mutate(() => api(`/v1/policies/${selected}/validate`, { method: "POST" }))}>Validate and analyze</button>
            <button onClick={() => act.mutate(() => api(`/v1/policies/${selected}/run-tests`, { method: "POST" }))}>Run saved tests</button>
            {publisher && (
              <label style={{ display: "inline-flex", gap: "0.4rem", alignItems: "center", margin: 0 }}>
                <input type="checkbox" style={{ width: "auto" }} checked={requireTests} onChange={(e) => setRequireTests(e.target.checked)} />
                Require saved tests to pass before publishing
              </label>
            )}
            {publisher && <button className="primary" onClick={() => act.mutate(() => api(`/v1/policies/${selected}/publish`, { json: { require_tests_pass: requireTests } }))}>Publish</button>}
            {publisher && <button className="primary" onClick={() => { if (window.confirm("Activate this version for all new calls?")) act.mutate(() => api("/v1/policy-activations", { json: { policy_version_id: selected } })); }}>Activate</button>}
            <button onClick={() => act.mutate(() => api(`/v1/policies/${selected}`).then((v) => { setText(JSON.stringify((v as { document: unknown }).document, null, 2)); return v; }))}>Load document into editor</button>
          </div>
        </div>
      )}
      {author && (
        <>
          <h2>Editor</h2>
          <label htmlFor="pkey">Policy key</label>
          <input id="pkey" value={key} onChange={(e) => setKey(e.target.value)} pattern="[a-z0-9_.\-]{1,64}" />
          <label htmlFor="pdoc">Policy document (JSON, schema 1)</label>
          <textarea id="pdoc" value={text} onChange={(e) => setText(e.target.value)} spellCheck={false} />
          <div className="row" style={{ marginTop: "0.6rem" }}>
            <button className="primary" onClick={() => act.mutate(() => api("/v1/policies", { json: { key, document: parse() } }))}>Save as new draft version</button>
          </div>
          <h2>Visual composer</h2>
          <p className="muted">Edits the same document as the JSON editor above. Anything it does not model is preserved exactly.</p>
          <PolicyComposer text={text} onChange={setText} />
        </>
      )}
      {err && <p className="err" role="alert">{err}</p>}
      {out !== null && (
        <>
          <h2>Result</h2>
          <IssuesView value={out} />
          <Json value={out} />
        </>
      )}
    </>
  );
}

function IssuesView({ value }: { value: unknown }) {
  const v = value as { issues?: Issue[]; findings?: Finding[]; status?: string; total?: number; failed?: number };
  return (
    <>
      {v.status === "not_tested" && <p role="status" data-testid="tests-status"><Badge tone="hold">Not tested</Badge> No test cases exist for this version, so nothing has been verified. Add test cases before relying on this result.</p>}
      {v.status === "passed" && <p role="status" data-testid="tests-status"><Badge tone="ok">Passed</Badge> All {v.total} saved test case(s) passed.</p>}
      {v.status === "failed" && <p role="status" data-testid="tests-status"><Badge tone="deny">Failed</Badge> {v.failed} of {v.total} saved test case(s) failed.</p>}
      {v.issues && v.issues.length > 0 && <ul className="err">{v.issues.map((i, n) => <li key={n}><span className="mono">{i.pointer || "/"}</span> {i.message}</li>)}</ul>}
      {v.findings && v.findings.length > 0 && <ul>{v.findings.map((f, n) => <li key={n}><Badge tone="hold">{f.code}</Badge> {f.message}</li>)}</ul>}
    </>
  );
}

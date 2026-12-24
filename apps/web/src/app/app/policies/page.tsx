"use client";

import { useEffect, useReducer, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "@/lib/api";
import { can } from "@/lib/access";
import { describeError } from "@/lib/errors";
import { initialState, isDirty, planSave, reducer } from "@/lib/policyEditor";
import { PolicyMonaco } from "@/features/policy/PolicyMonaco";
import { PolicyDiff } from "@/features/policy/PolicyDiff";
import { TestCaseTable, type TestReport } from "@/features/policy/TestCaseTable";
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
  const [ed, dispatch] = useReducer(reducer, initialState);
  const [out, setOut] = useState<{ id: string; data: unknown } | null>(null);
  const [requireTests, setRequireTests] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const loadSeq = useRef(0);
  const author = can(me, ["POST", "/v1/policies"]);
  const publisher = can(me, ["POST", "/v1/policies/{pid}/publish"]);
  const mayValidate = can(me, ["POST", "/v1/policies/{pid}/validate"]);
  const mayTest = can(me, ["POST", "/v1/policies/{pid}/run-tests"]);
  const mayActivate = can(me, ["POST", "/v1/policy-activations"]);
  const mayRead = can(me, ["GET", "/v1/policies/{pid}"]);
  const dirty = isDirty(ed);
  const selected = ed.selected;
  const selectedVersion = list.data?.find((v) => v.id === selected) ?? null;

  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => { e.preventDefault(); };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  const act = useMutation({
    mutationFn: ({ run }: { id: string; run: () => Promise<unknown> }) => run(),
    onMutate: () => { setOut(null); setErr(null); },
    onSuccess: (data, { id }) => {
      setOut({ id, data });
      void qc.invalidateQueries({ queryKey: ["policies"] });
    },
    onError: (e) => setErr(describeError(e).detail),
  });

  const confirmDiscard = (what: string): boolean => !dirty || window.confirm(`You have unsaved changes in the editor. ${what} will discard them. Continue?`);

  /** Loads a version into the editor. Late responses from earlier requests are ignored by token. */
  async function openInEditor(v: Version) {
    if (ed.source?.id === v.id && !dirty) return;
    if (!confirmDiscard(`Opening ${v.key} v${v.version}`)) return;
    const token = ++loadSeq.current;
    dispatch({ type: "load_start", token });
    try {
      const full = await api<{ document: unknown }>(`/v1/policies/${v.id}`);
      dispatch({ type: "load_ok", token, source: { id: v.id, key: v.key, version: v.version, status: v.status }, document: full.document });
    } catch (e) {
      dispatch({ type: "load_fail", token, message: describeError(e).detail });
    }
  }

  async function save() {
    const plan = planSave(ed);
    if (!plan.ok) { setErr(plan.reason); return; }
    setSaving(true);
    try {
      const created = await api<{ id: string; version: number; issues?: Issue[] }>("/v1/policies", { json: { key: plan.key, document: JSON.parse(ed.text) as unknown } });
      dispatch({ type: "saved", source: { id: created.id, key: plan.key, version: created.version, status: "draft" } });
      setOut({ id: created.id, data: created });
      setErr(null);
      void qc.invalidateQueries({ queryKey: ["policies"] });
    } catch (e) {
      setErr(describeError(e).detail);
    } finally {
      setSaving(false);
    }
  }

  const plan = planSave(ed);
  const savedKindLabel = plan.ok && plan.kind === "save_as" ? "Save as new policy" : "Save as new draft version";

  return (
    <>
      <h1>Policies</h1>
      <p className="muted">Policies are typed, versioned and immutable once published. Evaluation is deterministic and never delegated to a model.</p>
      {list.isLoading ? <Loading what="policy versions" /> : list.error ? <ErrorBox error={list.error} retry={() => void list.refetch()} /> : list.data?.length === 0 ? <Empty>No policy has been created. Tasks cannot be issued until one is active.</Empty> : (
        <div className="table-wrap"><table aria-label="Policy versions"><thead><tr><th>Key</th><th>Version</th><th>Status</th><th>IR hash</th><th><span className="sr">Actions</span></th></tr></thead>
          <tbody>{list.data?.map((v) => (
            <tr key={v.id} className={v.id === selected ? "sel" : ""}><td className="wrap">{v.key}</td><td>{v.version}</td><td><Badge tone={stateTone(v.status)}>{v.status}</Badge></td><td className="mono">{v.ir_hash?.slice(0, 16) ?? ""}</td>
              <td><button aria-pressed={v.id === selected} aria-label={`Select ${v.key} version ${v.version}`} disabled={act.isPending || saving} onClick={() => {
                if (v.id !== selected) { setOut(null); setErr(null); }
                dispatch({ type: "select", id: v.id });
              }}>Select</button></td></tr>))}</tbody></table></div>
      )}
      {selected && (
        <div className="card" style={{ marginTop: "1rem" }} aria-label="Selected version">
          <strong>Selected version</strong>{" "}
          <span className="mono wrap">{selectedVersion ? `${selectedVersion.key} v${selectedVersion.version}` : selected.slice(0, 8)}</span>
          <div className="row" style={{ marginTop: "0.6rem" }}>
            {mayValidate && <button disabled={act.isPending || saving} onClick={() => act.mutate({
              id: selected, run: () => api(`/v1/policies/${selected}/validate`, { method: "POST" }),
            })}>Validate and analyze</button>}
            {mayTest && <button disabled={act.isPending || saving} onClick={() => act.mutate({
              id: selected, run: () => api<TestReport>(`/v1/policies/${selected}/run-tests`, { method: "POST" }),
            })}>Run saved tests</button>}
            {publisher && (
              <label style={{ display: "inline-flex", gap: "0.4rem", alignItems: "center", margin: 0 }}>
                <input type="checkbox" style={{ width: "auto" }} checked={requireTests} onChange={(e) => setRequireTests(e.target.checked)} />
                Require saved tests to pass before publishing
              </label>
            )}
            {publisher && <button className="primary" disabled={act.isPending || saving} onClick={() => {
              if (window.confirm("Publish the selected saved version? Published versions cannot be edited.")) {
                act.mutate({ id: selected, run: () => api(`/v1/policies/${selected}/publish`, { json: { require_tests_pass: requireTests } }) });
              }
            }}>Publish</button>}
            {mayActivate && <button className="primary" disabled={act.isPending || saving} onClick={() => {
              if (window.confirm("Activate this version for all new calls?")) {
                act.mutate({ id: selected, run: () => api("/v1/policy-activations", { json: { policy_version_id: selected } }) });
              }
            }}>Activate</button>}
            {author && mayRead && selectedVersion && <button onClick={() => void openInEditor(selectedVersion)}>Open in editor</button>}
          </div>
          {dirty && <p className="muted">Version actions use the saved document. Unsaved changes stay in the editor.</p>}
          {act.isPending && <p role="status">Waiting for the server…</p>}
          {out && out.id === selected && out.data != null && (
            <section aria-label="Server result">
              <h2>Result</h2>
              <IssuesView value={out.data} />
              <details><summary>View server response</summary><Json value={out.data} /></details>
            </section>
          )}
          {mayRead && selectedVersion && <PolicyDiff key={selected} target={selectedVersion} versions={list.data ?? []} />}
        </div>
      )}
      {author && (
        <>
          <h2>Editor</h2>
          <div className="card" aria-label="Editor source and destination" data-testid="editor-source">
            {ed.source ? (
              <p style={{ margin: 0 }}>
                Loaded from <strong className="wrap">{ed.source.key}</strong> version <strong>{ed.source.version}</strong> <Badge tone={stateTone(ed.source.status)}>{ed.source.status}</Badge>.
                {ed.source.status === "published" && " Published versions never change; saving creates a new draft."}
              </p>
            ) : (
              <p style={{ margin: 0 }}>New document, not based on a saved version.</p>
            )}
            {ed.loading && <p role="status" className="muted">Loading document…</p>}
            {ed.loadError && <p className="err" role="alert">Could not load the document: {ed.loadError}</p>}
            <p role="status" data-testid="dirty-state" className={dirty ? "" : "muted"} style={{ margin: "0.4rem 0 0" }}>{dirty ? "Unsaved changes in the editor." : "No unsaved changes."}</p>
            {ed.source && !ed.saveAs ? (
              <div style={{ marginTop: "0.6rem" }}>
                <div>Destination: new draft version of <strong className="wrap" data-testid="dest-key">{ed.destKey}</strong></div>
                <button style={{ marginTop: "0.4rem" }} onClick={() => dispatch({ type: "begin_save_as" })}>Save as a different key…</button>
              </div>
            ) : (
              <div style={{ marginTop: "0.4rem" }}>
                <label htmlFor="pkey">{ed.source ? "New policy key (Save As)" : "Policy key"}</label>
                <input id="pkey" value={ed.destKey} onChange={(e) => dispatch({ type: "set_dest", key: e.target.value })} pattern="[a-z0-9_.\-]{1,64}" aria-describedby="pkey-help" />
                <div id="pkey-help" className="muted">Lowercase letters, digits, dot, underscore, hyphen. Saving under a key that exists adds a version to it.</div>
                {ed.source && <button style={{ marginTop: "0.4rem" }} onClick={() => dispatch({ type: "cancel_save_as" })}>Cancel Save As</button>}
              </div>
            )}
          </div>
          <PolicyMonaco value={ed.text} onChange={(text) => dispatch({ type: "edit", text })} />
          <div className="row" style={{ marginTop: "0.6rem" }}>
            <button className="primary" disabled={saving || act.isPending || ed.loading || !plan.ok} aria-describedby={!plan.ok ? "save-why" : undefined} onClick={() => void save()}>{saving ? "Saving…" : savedKindLabel}</button>
            <button disabled={ed.loading} onClick={() => { if (confirmDiscard("Starting a new document")) dispatch({ type: "new_document" }); }}>Start a new document</button>
            {ed.source && <button disabled={!dirty} onClick={() => { if (window.confirm("Discard your changes and restore the loaded document?")) dispatch({ type: "edit", text: ed.baseline }); }}>Discard changes</button>}
          </div>
          {!plan.ok && <p id="save-why" className="muted" data-testid="save-blocked">Cannot save yet: {plan.reason}</p>}
          <h2>Visual composer</h2>
          <p className="muted">Edits the same document as the JSON editor above. Anything it does not model is preserved exactly.</p>
          <PolicyComposer text={ed.text} onChange={(t) => dispatch({ type: "edit", text: t })} />
        </>
      )}
      {err && <p className="err" role="alert">{err}</p>}
    </>
  );
}

function IssuesView({ value }: { value: unknown }) {
  const v = value as { issues?: Issue[]; findings?: Finding[]; blocking?: boolean };
  const tests = value as TestReport;
  return (
    <>
      {typeof v.blocking === "boolean" && (
        <p role="status" data-testid="server-validation">
          <Badge tone={v.blocking ? "deny" : "ok"}>{v.blocking ? "Validation blocked" : "Validation passed"}</Badge>
          {" "}{v.issues?.length ?? 0} issues · {v.findings?.length ?? 0} findings
        </p>
      )}
      {v.issues && v.issues.length > 0 && <ul className="err">{v.issues.map((i, n) => (
        <li key={n}><span className="mono">{i.pointer || "/"}</span> {i.message}</li>
      ))}</ul>}
      {v.findings && v.findings.length > 0 && <ul>{v.findings.map((f, n) => (
        <li key={n}>
          <Badge tone="hold">{f.severity} · {f.code}</Badge> {f.message}
          {f.rule_ids?.length > 0 && <span className="mono wrap"> · {f.rule_ids.join(", ")}</span>}
        </li>
      ))}</ul>}
      {Array.isArray(tests.results) && <TestCaseTable report={tests} />}
    </>
  );
}

"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { JsonEditor, type JsonSchemaBinding } from "@/components/monaco";
import { ErrorBox, Loading } from "@/components/ui";
import { api } from "@/lib/api";

const path = "inmemory://policy/draft.json";
type Marker = { startLineNumber: number; message: string; severity: number };
type Schema = Record<string, unknown> & {
  $id: string;
  "x-agent-boundary"?: { semantic_only?: string[] };
};

async function getSchema(): Promise<Schema> {
  const schema = await api<Schema>("/v1/policies/schema");
  if (schema.$id !== "urn:agent-boundary:policy-document:v1") {
    throw new Error("Unrecognized policy schema. Use plain JSON and validate on the server.");
  }
  return schema;
}

function CheckedEditor({ schema, value, onChange }: {
  schema: Schema; value: string; onChange: (text: string) => void;
}) {
  const [markers, setMarkers] = useState<Marker[]>([]);
  const binding: JsonSchemaBinding = { uri: schema.$id, schema, fileMatch: [path] };
  const limits = schema["x-agent-boundary"]?.semantic_only ?? [];
  return (
    <div data-testid="policy-monaco" style={{ minWidth: 0 }}>
      <p className="muted">
        Inline checks cover JSON structure. Save a draft and choose Validate and analyze
        for the server decision. Press Ctrl+M to let Tab move out of the editor.
      </p>
      <JsonEditor ariaLabel="Policy document" path={path} value={value}
        onChange={onChange} schema={binding} onMarkers={setMarkers} />
      <div data-testid="policy-markers">
        <p role="status">Editor diagnostics: {markers.length}</p>
        {markers.length > 0 && <ul>{markers.map((m, i) => (
          <li key={i} className="wrap">Line {m.startLineNumber} — {m.message}</li>
        ))}</ul>}
      </div>
      {limits.length > 0 && <details>
        <summary>Additional server checks</summary>
        <ul>{limits.map((rule) => <li key={rule}>{rule}</li>)}</ul>
      </details>}
    </div>
  );
}

/** Both editing modes share the existing reducer and its dirty/save-as semantics. */
export function PolicyMonaco({ value, onChange }: {
  value: string; onChange: (text: string) => void;
}) {
  const [rich, setRich] = useState(false);
  const schema = useQuery({
    queryKey: ["operations-policy-schema", 1],
    queryFn: getSchema,
    staleTime: Infinity,
    enabled: rich,
    retry: false,
  });
  return (
    <section aria-label="Document format" style={{ marginBlock: "1rem" }}>
      <div className="row" role="group" aria-label="Editing mode">
        <button aria-pressed={!rich} onClick={() => setRich(false)}>Plain JSON</button>
        <button aria-pressed={rich} onClick={() => setRich(true)}>Monaco with schema</button>
      </div>
      {rich && schema.isLoading && <Loading what="policy schema" />}
      {rich && schema.error && <ErrorBox error={schema.error} retry={() => void schema.refetch()} />}
      {rich && schema.data ?
        <CheckedEditor schema={schema.data} value={value} onChange={onChange} /> :
        <>
          <label htmlFor="pdoc">Policy document (JSON, schema 1)</label>
          <textarea id="pdoc" value={value} onChange={(e) => onChange(e.target.value)} spellCheck={false} />
        </>}
    </section>
  );
}

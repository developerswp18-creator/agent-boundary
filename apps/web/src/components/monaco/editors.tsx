"use client";

/**
 * Generic Monaco editors (shared, owner: Hamza). Feature UIs (for example the Policy Studio)
 * build on these; they do not configure Monaco themselves.
 *
 * Both components are client-only and load the editor lazily from MONACO_BASE when they mount.
 */
import Editor, { DiffEditor, type BeforeMount, type OnMount } from "@monaco-editor/react";
import { useCallback } from "react";
import { ensureMonaco, jsonDiagnostics, type JsonSchemaBinding } from "./setup";

ensureMonaco();

/**
 * Input through Monaco's hidden textarea instead of the browser EditContext API. The textarea
 * path is Monaco's long-standing input and screen-reader path; with EditContext, automated
 * keyboard input in Chromium did not reach the model in CI (Phase 005.1 spike).
 */
const INPUT_OPTIONS = { editContext: false } as Record<string, unknown>;

type JsonDefaults = { setDiagnosticsOptions: (options: ReturnType<typeof jsonDiagnostics>) => void };

/** Monaco has exposed the JSON language defaults under two paths across releases. */
function jsonDefaults(monaco: unknown): JsonDefaults {
  const m = monaco as { json?: { jsonDefaults?: JsonDefaults }; languages?: { json?: { jsonDefaults?: JsonDefaults } } };
  const d = m.json?.jsonDefaults ?? m.languages?.json?.jsonDefaults;
  if (!d) throw new Error("Monaco JSON language support is not available");
  return d;
}

export type JsonEditorProps = {
  value: string;
  onChange?: (value: string) => void;
  /** Model URI, for example "inmemory://policy/draft.json". Must match `schema.fileMatch`. */
  path: string;
  /** Optional JSON Schema binding (for example from GET /v1/policies/schema). */
  schema?: JsonSchemaBinding;
  ariaLabel: string;
  height?: string;
  readOnly?: boolean;
  /** Called with Monaco's current validation markers whenever they change. */
  onMarkers?: (markers: { message: string; startLineNumber: number; severity: number }[]) => void;
  onReady?: OnMount;
};

export function JsonEditor({ value, onChange, path, schema, ariaLabel, height = "24rem", readOnly = false, onMarkers, onReady }: JsonEditorProps) {
  const beforeMount = useCallback<BeforeMount>((monaco) => {
    jsonDefaults(monaco).setDiagnosticsOptions(jsonDiagnostics(schema ? [schema] : []));
  }, [schema]);
  return (
    <Editor
      height={height}
      language="json"
      theme="vs-dark"
      path={path}
      value={value}
      beforeMount={beforeMount}
      onMount={onReady}
      onChange={(v) => onChange?.(v ?? "")}
      onValidate={(m) => onMarkers?.(m.map((x) => ({ message: x.message, startLineNumber: x.startLineNumber, severity: x.severity })))}
      loading={<p className="muted" role="status">Loading editor…</p>}
      options={{ ...INPUT_OPTIONS, readOnly, ariaLabel, minimap: { enabled: false }, automaticLayout: true, scrollBeyondLastLine: false, tabSize: 2, fixedOverflowWidgets: true }}
    />
  );
}

export type JsonDiffEditorProps = { original: string; modified: string; ariaLabel: string; height?: string };

export function JsonDiffEditor({ original, modified, ariaLabel, height = "24rem" }: JsonDiffEditorProps) {
  return (
    <DiffEditor
      height={height}
      language="json"
      theme="vs-dark"
      original={original}
      modified={modified}
      loading={<p className="muted" role="status">Loading diff…</p>}
      options={{ ...INPUT_OPTIONS, readOnly: true, originalEditable: false, ariaLabel, minimap: { enabled: false }, automaticLayout: true, renderSideBySide: true }}
    />
  );
}

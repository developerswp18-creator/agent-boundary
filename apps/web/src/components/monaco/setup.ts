/**
 * Monaco initialization contract (shared, owner: Hamza).
 *
 * The editor code is served from this origin at MONACO_BASE (copied from the lockfile-pinned
 * monaco-editor package by scripts/copy-monaco.mjs during `pnpm gen`). Call `ensureMonaco()`
 * before mounting any @monaco-editor/react component; the wrappers in ./editors.tsx do this.
 * Never point the loader at a CDN: the CSP (script-src 'self') blocks it on purpose.
 */
import { loader } from "@monaco-editor/react";

export const MONACO_BASE = "/monaco/vs";

let configured = false;

export function ensureMonaco(): void {
  if (configured) return;
  loader.config({ paths: { vs: MONACO_BASE } });
  configured = true;
}

/** JSON diagnostics options. Schemas are passed inline; Monaco never fetches $schema URLs. */
export type JsonSchemaBinding = { uri: string; schema: unknown; fileMatch: string[] };

export function jsonDiagnostics(schemas: JsonSchemaBinding[]) {
  return { validate: true, allowComments: false, enableSchemaRequest: false, schemaValidation: "error" as const, schemas };
}

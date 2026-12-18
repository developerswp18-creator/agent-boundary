/**
 * Policy editor state, kept pure so the rules are testable.
 *
 * Four things are deliberately separate:
 *  - selected: the row the operator picked in the version list (used for validate/publish/etc.)
 *  - source:   the version whose document was loaded into the editor (key, version, status)
 *  - text:     the editable document (JSON); the composer reads and writes this same text
 *  - destKey:  the key a save will write to. It follows the loaded key; it only differs after an
 *              explicit "Save as a different key".
 * Saving never edits a published version: it always creates a new draft version.
 */

export const KEY_PATTERN = /^[a-z0-9_.-]{1,64}$/;
export const BLANK_DOC = '{\n  "schema": 1,\n  "name": "my-policy",\n  "rules": []\n}';

export type Source = { id: string; key: string; version: number; status: string };

export type EditorState = {
  selected: string | null;
  source: Source | null;
  text: string;
  baseline: string;
  destKey: string;
  saveAs: boolean;
  token: number; // identifies the latest load request; older responses are ignored
  loading: boolean;
  loadError: string | null;
};

export const initialState: EditorState = {
  selected: null, source: null, text: BLANK_DOC, baseline: BLANK_DOC, destKey: "",
  saveAs: false, token: 0, loading: false, loadError: null,
};

export type Action =
  | { type: "select"; id: string | null }
  | { type: "load_start"; token: number }
  | { type: "load_ok"; token: number; source: Source; document: unknown }
  | { type: "load_fail"; token: number; message: string }
  | { type: "edit"; text: string }
  | { type: "set_dest"; key: string }
  | { type: "begin_save_as" }
  | { type: "cancel_save_as" }
  | { type: "saved"; source: Source }
  | { type: "new_document" };

export const pretty = (v: unknown): string => JSON.stringify(v, null, 2);

/** Equal as JSON when both parse (formatting is not a change); otherwise equal as text. */
export function sameDocument(a: string, b: string): boolean {
  if (a === b) return true;
  try {
    return JSON.stringify(JSON.parse(a)) === JSON.stringify(JSON.parse(b));
  } catch {
    return false;
  }
}

export const isDirty = (s: EditorState): boolean => !sameDocument(s.text, s.baseline);

export function reducer(s: EditorState, a: Action): EditorState {
  switch (a.type) {
    case "select":
      return { ...s, selected: a.id };
    case "load_start":
      return { ...s, token: a.token, loading: true, loadError: null };
    case "load_ok": {
      if (a.token !== s.token) return s; // a newer request superseded this response
      const text = pretty(a.document);
      return { ...s, source: a.source, text, baseline: text, destKey: a.source.key, saveAs: false, loading: false, loadError: null };
    }
    case "load_fail":
      if (a.token !== s.token) return s;
      return { ...s, loading: false, loadError: a.message };
    case "edit":
      return { ...s, text: a.text };
    case "set_dest":
      // With a loaded source, the destination only changes in explicit Save As mode.
      if (s.source && !s.saveAs) return s;
      return { ...s, destKey: a.key };
    case "begin_save_as":
      return s.source ? { ...s, saveAs: true } : s;
    case "cancel_save_as":
      return { ...s, saveAs: false, destKey: s.source?.key ?? s.destKey };
    case "saved":
      return { ...s, source: a.source, baseline: s.text, destKey: a.source.key, saveAs: false, selected: a.source.id };
    case "new_document":
      return { ...initialState, token: s.token + 1_000_000, selected: s.selected }; // invalidates in-flight loads
  }
}

export type SavePlan = { ok: true; key: string; kind: "new_version" | "save_as" | "new_policy" } | { ok: false; reason: string };

/** What a save would do, or why it cannot. Never targets a key other than the shown destination. */
export function planSave(s: EditorState): SavePlan {
  if (s.loading) return { ok: false, reason: "The document is still loading." };
  const key = s.destKey.trim();
  if (!KEY_PATTERN.test(key)) return { ok: false, reason: "The key must be 1 to 64 characters: lowercase letters, digits, dot, underscore or hyphen." };
  try {
    const v = JSON.parse(s.text) as unknown;
    if (typeof v !== "object" || v === null || Array.isArray(v)) return { ok: false, reason: "The document must be a JSON object." };
  } catch {
    return { ok: false, reason: "The editor does not contain valid JSON." };
  }
  if (!s.source) return { ok: true, key, kind: "new_policy" };
  if (key !== s.source.key) return s.saveAs ? { ok: true, key, kind: "save_as" } : { ok: false, reason: "The destination differs from the loaded policy. Use Save as a different key." };
  return { ok: true, key, kind: "new_version" };
}

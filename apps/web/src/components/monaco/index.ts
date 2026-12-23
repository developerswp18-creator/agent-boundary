/**
 * Import Monaco editors through this module only. It lazy-loads the editor bundle on the client
 * (no server rendering), so pages that never show an editor pay nothing.
 */
import dynamic from "next/dynamic";

export { MONACO_BASE, type JsonSchemaBinding } from "./setup";
export type { JsonEditorProps, JsonDiffEditorProps } from "./editors";

export const JsonEditor = dynamic(() => import("./editors").then((m) => m.JsonEditor), { ssr: false });
export const JsonDiffEditor = dynamic(() => import("./editors").then((m) => m.JsonDiffEditor), { ssr: false });

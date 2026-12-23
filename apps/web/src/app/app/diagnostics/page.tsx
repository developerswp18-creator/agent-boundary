import { notFound } from "next/navigation";
import { FoundationDiagnostics } from "./FoundationDiagnostics";

// Read the flag at request time, not at build time.
export const dynamic = "force-dynamic";

/**
 * Integration diagnostics for shared front-end infrastructure (Monaco hosting, JSON schema
 * binding, WebCrypto, ZIP reading). Off unless the web server runs with AB_DIAGNOSTICS=1; CI
 * enables it for the browser tests. It is not linked from navigation and uses only real API
 * data with the signed-in operator's own permissions.
 */
export default function DiagnosticsPage() {
  if (process.env.AB_DIAGNOSTICS !== "1") notFound();
  return <FoundationDiagnostics />;
}

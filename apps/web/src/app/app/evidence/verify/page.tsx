"use client";

import Link from "next/link";
import { VerifyDropzone } from "@/features/evidence/VerifyDropzone";

export default function VerifyEvidence() {
  return (
    <>
      <h1>Verify evidence</h1>
      <div className="card" role="note">
        <strong>What this proves and what it does not.</strong>
        <p className="ev-note">
          Tamper-evident, not immutable. A bundle that verifies has not been changed since its checkpoints were signed by that key.
          Truncation after the last checkpoint, rewriting by someone who holds the signing key, and events left out of an export are not detectable (ADR 0004).
          This check runs in your browser, but this deployment serves its code; for a check that does not depend on this service, use the offline verifier.
        </p>
      </div>
      <VerifyDropzone />
      <h2>Verify offline</h2>
      <p className="muted">The standalone verifier needs only its own dependencies and no connection to this service:</p>
      <pre>ab-verify evidence-bundle.zip --trusted-key &lt;64 hex characters&gt; --json</pre>
      <p className="muted">
        Exit code 0 means no check failed; its warnings say whether the key came from the bundle and how many events no signed checkpoint covers. Exit code 1 means
        verification failed (with the first failing sequence number), 2 malformed input.
      </p>
      <p>
        <Link href="/app/evidence">Evidence status and export</Link>
      </p>
    </>
  );
}

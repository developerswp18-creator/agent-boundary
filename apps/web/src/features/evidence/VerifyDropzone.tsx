"use client";

/**
 * In-browser evidence verification (T-EV-22). The chosen file is read and checked in this browser
 * with the TypeScript verifier; it is not uploaded, stored or sent anywhere. A trusted key is only
 * what the operator types in: neither the bundle's key nor the live service's key is used as one.
 * A result is shown only for the file and key it was computed with; changing either clears it.
 */
import { useEffect, useId, useRef, useState, type DragEvent } from "react";
import { Badge } from "@/components/ui";
import { detectWebCrypto, type WebCryptoSupport } from "@/lib/webcrypto";
import { NOT_CHECKED, OUTCOMES, exitCodeLabel, keyErrorMessage, notCheckedDetail, unsignedTailNote, type NotCheckedReason } from "./verify/outcomes";
import { DEFAULT_LIMITS, type CompatReport, type VerificationResult } from "./verify/types";
import { isPublicKeyHex, verifyZipBundle } from "./verify/verifyBundle";

type Run =
  | { state: "idle" }
  | { state: "running" }
  | { state: "done"; result: VerificationResult; file: string; keySupplied: boolean }
  | { state: "error"; message: string };

function unavailableReason(s: WebCryptoSupport): string | null {
  if (!s.secureContext) return "WebCrypto needs a secure connection (https or localhost).";
  if (!s.sha256) return "This browser cannot compute SHA-256 with WebCrypto.";
  if (!s.ed25519) return "This browser cannot verify Ed25519 signatures with WebCrypto.";
  return null;
}

const MIB = 1024 * 1024;
const MAX_MIB = DEFAULT_LIMITS.maxArchiveBytes / MIB;
const mib = (bytes: number) => `${Number((bytes / MIB).toFixed(2))} MiB`;
const LIMITS_NOTE =
  `In this browser: files up to ${mib(DEFAULT_LIMITS.maxArchiveBytes)}, at most ${DEFAULT_LIMITS.maxEntries} entries and ` +
  `${mib(DEFAULT_LIMITS.maxUncompressedBytes)} uncompressed. For a larger bundle, use ab-verify (below).`;

export function VerifyDropzone() {
  const fileId = useId();
  const keyId = useId();
  const [file, setFile] = useState<File | null>(null);
  const [key, setKey] = useState("");
  const [keyTouched, setKeyTouched] = useState(false);
  const [support, setSupport] = useState<WebCryptoSupport | null>(null);
  const [detectError, setDetectError] = useState<string | null>(null);
  const [run, setRun] = useState<Run>({ state: "idle" });
  const [dragging, setDragging] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  /** Incremented whenever the file or key changes, so a check still running for old inputs is discarded. */
  const generation = useRef(0);

  useEffect(() => {
    void detectWebCrypto().then(setSupport, (e: unknown) => setDetectError(e instanceof Error ? e.message : String(e)));
  }, []);

  const trimmed = key.trim();
  const keyInvalid = trimmed !== "" && !isPublicKeyHex(trimmed);
  const showKeyError = keyInvalid && keyTouched;
  const pending = support === null && detectError === null;
  const blocked = detectError !== null ? `The browser capability check failed: ${detectError}` : support ? unavailableReason(support) : null;
  const notChecked: NotCheckedReason = blocked ? "unavailable" : pending ? "pending" : keyInvalid ? "invalid_key" : "ready";
  const errorId = `${keyId}-error`;

  function invalidate() {
    generation.current += 1;
    setRun({ state: "idle" });
  }

  function choose(files: FileList | null) {
    setFile(files?.[0] ?? null);
    invalidate();
  }

  function changeKey(value: string) {
    setKey(value);
    invalidate();
  }

  async function verify() {
    setKeyTouched(true);
    if (!file || keyInvalid) return;
    const id = ++generation.current;
    const keySupplied = trimmed !== "";
    if (file.size > DEFAULT_LIMITS.maxArchiveBytes) {
      const message = `The file is larger than ${MAX_MIB} MiB, the limit for verification in the browser.`;
      setRun({ state: "done", file: file.name, keySupplied, result: { status: "unsupported", exitCode: null, report: null, message } });
      return;
    }
    setRun({ state: "running" });
    try {
      const bytes = new Uint8Array(await file.arrayBuffer());
      const result = await verifyZipBundle(bytes, keySupplied ? { trustedKeyHex: trimmed } : {});
      if (id === generation.current) setRun({ state: "done", result, file: file.name, keySupplied });
    } catch (e) {
      if (id === generation.current) setRun({ state: "error", message: e instanceof Error ? e.message : "unknown error" });
    }
  }

  function onDrop(e: DragEvent<HTMLDivElement>) {
    e.preventDefault();
    setDragging(false);
    choose(e.dataTransfer.files);
    if (input.current) input.current.value = "";
  }

  return (
    <section aria-labelledby="ev-verify-h" className="ev-verify">
      <h2 id="ev-verify-h">Verify a bundle in this browser</h2>
      <p className="muted">The file is read and checked here, in this browser. It is not uploaded, stored or sent anywhere.</p>
      {pending && <p className="muted" role="status">Checking what this browser supports…</p>}
      {blocked && (
        <div className="card" role="alert" data-testid="verify-unavailable">
          <strong>{OUTCOMES.unsupported.title}.</strong> {blocked} Use the offline verifier described below.
        </div>
      )}
      <div
        className={dragging ? "ev-drop ev-drop-active" : "ev-drop"}
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={(e) => {
          if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setDragging(false);
        }}
        onDrop={onDrop}
        data-testid="verify-dropzone"
      >
        <label htmlFor={fileId}>Evidence bundle (.zip)</label>
        <input id={fileId} ref={input} type="file" accept=".zip,application/zip" onChange={(e) => choose(e.target.files)} />
        <p className="muted">Choose the file, or drop it here.</p>
        <p className="muted" data-testid="verify-limits">{LIMITS_NOTE}</p>
        {file && <p className="mono" data-testid="verify-file">{file.name}, {file.size} bytes</p>}
      </div>
      <label htmlFor={keyId}>Trusted public key (hex, optional)</label>
      <input
        id={keyId}
        className="mono ev-key"
        value={key}
        onChange={(e) => changeKey(e.target.value)}
        onBlur={() => setKeyTouched(true)}
        aria-describedby={showKeyError ? `${keyId}-help ${errorId}` : `${keyId}-help`}
        aria-invalid={showKeyError}
        spellCheck={false}
        autoComplete="off"
      />
      <p id={`${keyId}-help`} className="muted">
        64 hex characters, obtained separately from this service, for example a copy you stored earlier. Without it, the result can only say that the bundle is consistent with the key it carries.
      </p>
      {showKeyError && (
        <p id={errorId} className="err" role="alert" data-testid="verify-key-error">
          {keyErrorMessage(trimmed)}
        </p>
      )}
      <div className="row">
        <button className="primary" onClick={() => void verify()} disabled={!file || keyInvalid || run.state === "running" || pending || Boolean(blocked)}>
          {run.state === "running" ? "Verifying…" : "Verify in this browser"}
        </button>
      </div>
      <div aria-live="polite">
        {run.state === "idle" && !file && <p className="muted" data-testid="verify-empty">No bundle chosen yet.</p>}
        {run.state === "idle" && file && (
          <p data-testid="verify-not-checked" data-reason={notChecked}>
            <Badge tone={NOT_CHECKED.tone}>{NOT_CHECKED.title}</Badge> {notCheckedDetail(notChecked)}
          </p>
        )}
        {run.state === "running" && <p role="status">Verifying {file?.name}…</p>}
        {run.state === "done" && <ResultView result={run.result} file={run.file} keySupplied={run.keySupplied} />}
        {run.state === "error" && (
          <div className="card err" role="alert" data-testid="verify-error">
            <strong>Verification could not be completed.</strong> {run.message}
            <button onClick={() => void verify()}>Try again</button>
          </div>
        )}
      </div>
    </section>
  );
}

function ResultView({ result, file, keySupplied }: { result: VerificationResult; file: string; keySupplied: boolean }) {
  const o = OUTCOMES[result.status];
  const r = result.report;
  const tail = r ? unsignedTailNote(r) : null;
  return (
    <div className="card ev-result" data-testid="verify-result" data-status={result.status}>
      <h3>
        <Badge tone={o.tone}>{o.title}</Badge>
      </h3>
      {tail && <p className="ev-tail" data-testid="verify-unsigned-tail">{tail}</p>}
      <p>{o.detail}</p>
      {result.message && <p className="mono" data-testid="verify-message">{result.message}</p>}
      <div className="table-wrap">
        <table aria-label="Verification report">
          <tbody>
            <tr><th>File</th><td className="mono">{file}</td></tr>
            <tr><th>Expected ab-verify exit code (can differ on unusual input; run ab-verify to confirm)</th><td className="mono">{exitCodeLabel(result.exitCode)}</td></tr>
            {r && <ReportRows report={r} keySupplied={keySupplied} />}
          </tbody>
        </table>
      </div>
      {r && r.warnings.length > 0 && (
        <>
          <h4>Warnings</h4>
          <ul data-testid="verify-warnings">{r.warnings.map((w, i) => <li key={i}>{w}</li>)}</ul>
        </>
      )}
    </div>
  );
}

function ReportRows({ report: r, keySupplied }: { report: CompatReport; keySupplied: boolean }) {
  const f = r.first_failure;
  return (
    <>
      <tr><th>First failure</th><td className="mono">{f === null ? "none" : `${f.seq === null ? "" : `seq ${f.seq}: `}${f.reason}`}</td></tr>
      <tr><th>Events</th><td className="mono">{r.events}</td></tr>
      <tr><th>Checkpoints</th><td className="mono">{r.checkpoints}</td></tr>
      <tr><th>Events after the last checkpoint (chained, unsigned)</th><td className="mono">{r.chained_unsigned}</td></tr>
      <tr><th>Contiguous export</th><td>{r.contiguous ? "yes" : "no: chain continuity is not checked"}</td></tr>
      <tr><th>Public key</th><td>{r.key_trust === "independent" && keySupplied ? "the key you supplied" : "the bundle's own key (no key entered), not independently trusted"}</td></tr>
    </>
  );
}

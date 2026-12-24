/**
 * T-EV-22: in-browser evidence verification against a real export from the compose stack.
 * Needs E2E_CREDENTIALS (the CI web job). Every case uses a disposable copy of a fresh export.
 * The test reads the public key from /v1/evidence/status and types it in, standing in for an
 * operator who obtained the key separately; the page itself never fills it in.
 */
import AxeBuilder from "@axe-core/playwright";
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { expect, test, type Page, type Request, type WebSocket } from "@playwright/test";
import { strFromU8, strToU8, unzipSync, zipSync } from "fflate";

const credFile = process.env.E2E_CREDENTIALS;
test.skip(!credFile, "E2E_CREDENTIALS not set: the evidence suite needs the compose stack");

function password(role: string): string {
  const rows = Object.fromEntries(readFileSync(credFile as string, "utf8").split("\n").filter(Boolean).map((l) => l.split("\t") as [string, string]));
  return rows[`dev-${role}`] as string;
}

async function login(page: Page, role: string) {
  await page.goto("/login");
  await page.getByLabel("Username").fill(`dev-${role}`);
  await page.getByLabel("Password").fill(password(role));
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
}

async function freshExport(page: Page): Promise<{ zip: Buffer; key: string }> {
  const me = (await (await page.request.get("/v1/auth/me")).json()) as { csrf_token: string };
  const status = (await (await page.request.get("/v1/evidence/status")).json()) as { public_key: string };
  const res = await page.request.post("/v1/evidence/exports", { headers: { "X-CSRF-Token": me.csrf_token }, data: {} });
  expect(res.status()).toBe(200);
  return { zip: await res.body(), key: status.public_key };
}

/** Flip one recorded policy outcome and update the manifest hash, so only the hash chain can catch it. */
function tamper(zip: Buffer): { zip: Buffer; seq: number } {
  const files = unzipSync(new Uint8Array(zip));
  const lines = strFromU8(files["events.jsonl"] as Uint8Array).split("\n");
  const i = lines.findIndex((l) => l.includes('"type":"policy.decided"') && /"outcome":"(allow|deny)"/.test(l));
  expect(i, "the export should contain a policy decision").toBeGreaterThanOrEqual(0);
  const line = lines[i] as string;
  lines[i] = line.includes('"outcome":"allow"') ? line.replace('"outcome":"allow"', '"outcome":"deny"') : line.replace('"outcome":"deny"', '"outcome":"allow"');
  const events = strToU8(lines.join("\n"));
  const manifest = JSON.parse(strFromU8(files["manifest.json"] as Uint8Array)) as { files: Record<string, string> };
  manifest.files["events.jsonl"] = createHash("sha256").update(events).digest("hex");
  const out = zipSync({ ...files, "events.jsonl": events, "manifest.json": strToU8(JSON.stringify(manifest)) });
  return { zip: Buffer.from(out), seq: (JSON.parse(line) as { envelope: { seq: number } }).envelope.seq };
}

async function choose(page: Page, zip: Buffer, key?: string) {
  await page.goto("/app/evidence/verify");
  await expect(page.getByRole("heading", { name: "Verify evidence" })).toBeVisible();
  await page.getByLabel("Evidence bundle (.zip)").setInputFiles({ name: "evidence-bundle.zip", mimeType: "application/zip", buffer: zip });
  if (key !== undefined) await page.getByLabel("Trusted public key (hex, optional)").fill(key);
  await expect(page.getByTestId("verify-not-checked")).toContainText("Not checked");
}

/** Leaves the browser, unlike data: and blob: URLs, which are read locally. */
const isNetwork = (url: string) => /^(https?|wss?):$/.test(new URL(url).protocol);

async function verify(page: Page) {
  await page.getByRole("button", { name: "Verify in this browser" }).click();
  const result = page.getByTestId("verify-result");
  await expect(result).toBeVisible();
  return result;
}

test.beforeEach(async ({ page }) => {
  await login(page, "auditor");
});

test("a fresh export verifies independently with a supplied key, offline and without uploading", async ({ page }) => {
  const { zip, key } = await freshExport(page);
  await choose(page, zip, key);
  const origin = new URL(page.url()).origin;
  const requests: { method: string; url: string; body: boolean }[] = [];
  const sockets: string[] = [];
  const onRequest = (r: Request) => requests.push({ method: r.method(), url: r.url(), body: r.postDataBuffer() !== null });
  const onSocket = (ws: WebSocket) => sockets.push(ws.url());
  page.on("request", onRequest);
  page.on("websocket", onSocket);
  await page.context().setOffline(true);
  const result = await verify(page);
  await expect(result).toHaveAttribute("data-status", "independently_verified");
  await expect(result).toContainText("Independently verified");
  await expect(result).toContainText("the key you supplied");
  // Snapshot while still offline: a reconnect refetch or a link prefetch after this is not part of verifying.
  page.off("request", onRequest);
  page.off("websocket", onSocket);
  const during = [...requests];
  await page.context().setOffline(false);
  expect(during.filter((r) => r.method !== "GET"), "only GET requests while verifying").toEqual([]);
  expect(during.filter((r) => r.body), "no request body while verifying").toEqual([]);
  expect(during.filter((r) => isNetwork(r.url) && new URL(r.url).origin !== origin), "no other origin while verifying").toEqual([]);
  expect(sockets, "no WebSocket while verifying").toEqual([]);
});

test("without a supplied key the result is integrity only, and a new key clears it", async ({ page }) => {
  const { zip, key } = await freshExport(page);
  await choose(page, zip);
  const result = await verify(page);
  await expect(result).toHaveAttribute("data-status", "integrity_verified");
  await expect(result).toContainText("Integrity passed but independently untrusted");
  await expect(result).toContainText("not independently trusted");
  // A result describes the inputs it was computed with; it must not stay on screen for another key.
  await page.getByLabel("Trusted public key (hex, optional)").fill(key);
  await expect(page.getByTestId("verify-result")).toHaveCount(0);
  await expect(page.getByTestId("verify-not-checked")).toContainText("Not checked");
});

test("a different key fails verification", async ({ page }) => {
  const { zip, key } = await freshExport(page);
  await choose(page, zip, key.startsWith("0") ? "1".repeat(64) : "0".repeat(64));
  const result = await verify(page);
  await expect(result).toHaveAttribute("data-status", "failed");
  await expect(page.getByTestId("verify-message")).toContainText("checkpoint key differs from trusted key");
});

test("a tampered copy fails at the changed event", async ({ page }) => {
  const { zip, key } = await freshExport(page);
  const bad = tamper(zip);
  await choose(page, bad.zip, key);
  const result = await verify(page);
  await expect(result).toHaveAttribute("data-status", "failed");
  await expect(page.getByTestId("verify-message")).toContainText(`seq ${bad.seq}: event hash mismatch`);
});

test("a file that is not a bundle is malformed, and an invalid key is refused before checking", async ({ page }) => {
  await choose(page, Buffer.from("synthetic test data, not a zip\n"), "abc");
  await page.getByLabel("Trusted public key (hex, optional)").blur(); // the key error is shown after blur
  await expect(page.getByTestId("verify-key-error")).toContainText("Enter exactly 64 hex characters");
  await expect(page.getByRole("button", { name: "Verify in this browser" })).toBeDisabled();
  await page.getByLabel("Trusted public key (hex, optional)").fill("");
  const result = await verify(page);
  await expect(result).toHaveAttribute("data-status", "malformed");
});

test("the verify page has no serious accessibility violations and is linked from the evidence page", async ({ page }) => {
  await page.goto("/app/evidence");
  await page.getByRole("link", { name: "Verify a bundle in this browser" }).click();
  await expect(page.getByRole("heading", { name: "Verify evidence" })).toBeVisible();
  await page.waitForLoadState("networkidle");
  const res = await new AxeBuilder({ page }).analyze();
  const bad = res.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
  expect(bad.map((v) => `${v.id}: ${v.help}`)).toEqual([]);
});

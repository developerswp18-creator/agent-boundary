import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";

// Phase 005.4 security analyst UI against the real compose stack. CI runs the stack without a
// model provider and without the evidence upstream registered, so these tests cover the honest
// "not available" state, the label, role gating and the API's refusal. Live investigations are
// verified separately (docs/engineering/security-analyst.md).
const credFile = process.env.E2E_CREDENTIALS;
test.skip(!credFile, "E2E_CREDENTIALS not set: needs the compose stack");

function creds(role: string) {
  const rows = Object.fromEntries(readFileSync(credFile as string, "utf8").split("\n").filter(Boolean).map((l) => l.split("\t") as [string, string]));
  return { user: `dev-${role}`, pw: rows[`dev-${role}`] as string };
}
async function login(page: Page, role: string) {
  const c = creds(role);
  await page.goto("/login");
  await page.getByLabel("Username").fill(c.user);
  await page.getByLabel("Password").fill(c.pw);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("navigation", { name: "Main" })).toBeVisible();
}
const csrf = (page: Page) => page.evaluate(async () => ((await (await fetch("/v1/auth/me")).json()) as { csrf_token: string }).csrf_token);

test("the analyst workspace states what is missing and shows the label", async ({ page }) => {
  await login(page, "auditor");
  await page.getByRole("link", { name: "Security analyst" }).click();
  await expect(page.getByRole("heading", { name: "Security analyst", level: 1 })).toBeVisible();
  await expect(page.getByRole("note").first()).toHaveText("AI-generated analysis. Non-authoritative. Review the referenced evidence.");
  const cfg = page.getByTestId("analyst-config");
  await expect(cfg).toContainText("The analyst is not available yet");
  await expect(cfg).toContainText("AB_AGENT_ENABLED");
  await expect(cfg).toContainText("evidence upstream");
  await expect(cfg).toContainText("Keys are never entered in this browser");
  await expect(page.getByRole("form", { name: "Start an investigation" })).toHaveCount(0);
  await expect(page.locator("input[type=password]")).toHaveCount(0);
  const res = await new AxeBuilder({ page }).disableRules(["color-contrast"]).analyze();
  expect(res.violations).toEqual([]);
});

test("the API refuses investigations until the analyst is configured", async ({ page }) => {
  await login(page, "auditor");
  const cfg = (await (await page.request.get("/v1/investigations/config")).json()) as { ready: boolean; evidence_tools_missing: string[] };
  expect(cfg.ready).toBe(false);
  expect(cfg.evidence_tools_missing.length).toBe(6);
  const targets = (await (await page.request.get("/v1/investigations/targets")).json()) as { task_id: string }[];
  const r = await page.request.post("/v1/investigations", {
    headers: { "X-CSRF-Token": await csrf(page), "Idempotency-Key": `e2e-analyst-${Date.now()}` },
    data: { target_kind: "task", target_id: targets[0]?.task_id ?? "00000000-0000-0000-0000-000000000000", question: "Why was this tool call denied?" },
  });
  expect(r.status()).toBe(409);
  expect(((await r.json()) as { detail: { code: string } }).detail.code).toBe("analyst_not_configured");
});

test("roles without analyst access do not see it", async ({ page }) => {
  await login(page, "author");
  await expect(page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Security analyst" })).toHaveCount(0);
  await page.goto("/app/investigations");
  await expect(page.getByTestId("permission-denied")).toBeVisible();
});

test("an unknown investigation shows a not-found error", async ({ page }) => {
  await login(page, "auditor");
  await page.goto("/app/investigations/00000000-0000-0000-0000-000000000000");
  await expect(page.locator(".empty.err[role=alert]")).toBeVisible();
  await expect(page.locator(".empty.err[role=alert]")).toContainText("investigation_not_found");
});

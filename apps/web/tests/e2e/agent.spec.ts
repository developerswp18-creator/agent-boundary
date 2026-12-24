import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";

// Phase 005.3 agent runtime UI against the real compose stack. CI runs the stack without a
// model provider, so these tests cover the honest "not configured" state and the API's refusal.
// Live-model runs are verified separately (docs/engineering/agent-runtime.md).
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
  await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
}
const csrf = (page: Page) => page.evaluate(async () => ((await (await fetch("/v1/auth/me")).json()) as { csrf_token: string }).csrf_token);

test("the agent page shows the server's configuration state and no start form", async ({ page }) => {
  await login(page, "issuer");
  await page.getByRole("link", { name: "AI agent" }).click();
  await expect(page.getByRole("heading", { name: "AI agent", level: 1 })).toBeVisible();
  const notice = page.getByTestId("agent-config");
  await expect(notice).toContainText("Agent runtime is turned off");
  await expect(notice).toContainText("AB_AGENT_ENABLED");
  await expect(notice).toContainText("Keys are never entered in this browser");
  await expect(page.getByRole("form", { name: "Start an agent run" })).toHaveCount(0);
  await expect(page.locator("input[type=password]")).toHaveCount(0);
  await expect(page.getByRole("heading", { name: "Runs" })).toBeVisible();
  const res = await new AxeBuilder({ page }).disableRules(["color-contrast"]).analyze();
  expect(res.violations).toEqual([]);
});

test("the API refuses to start a run while the provider is not configured", async ({ page }) => {
  await login(page, "issuer");
  const cfg = (await (await page.request.get("/v1/agent-runs/config")).json()) as Record<string, unknown>;
  expect(cfg.configured).toBe(false);
  expect(Object.keys(cfg).sort()).toEqual(["configured", "enabled", "endpoint_host", "limits", "model", "provider", "reason"]);
  const tasks = (await (await page.request.get("/v1/agent-runs/tasks")).json()) as { task_id: string }[];
  const taskId = tasks[0]?.task_id ?? "00000000-0000-0000-0000-000000000000";
  const r = await page.request.post("/v1/agent-runs", {
    headers: { "X-CSRF-Token": await csrf(page), "Idempotency-Key": `e2e-${Date.now()}` },
    data: { task_id: taskId, objective: "Read /public/README.txt and summarize it" },
  });
  expect(r.status()).toBe(409);
  expect(((await r.json()) as { detail: { code: string } }).detail.code).toBe("agent_not_configured");
});

test("read-only roles see the agent area without start or cancel controls", async ({ page }) => {
  await login(page, "auditor");
  await page.getByRole("link", { name: "AI agent" }).click();
  await expect(page.getByTestId("agent-config")).toBeVisible();
  await expect(page.getByRole("button", { name: "Start run" })).toHaveCount(0);
  await expect(page.getByRole("button", { name: "Cancel run" })).toHaveCount(0);
});

test("an unknown run id shows a not-found error, not a blank page", async ({ page }) => {
  await login(page, "auditor");
  await page.goto("/app/agent-runs/00000000-0000-0000-0000-000000000000");
  // Next's route announcer also has role=alert; target the error box itself.
  await expect(page.locator(".empty.err[role=alert]")).toContainText("run_not_found");
});

// Phase 006 shell: section highlighting on detail routes and the narrow-screen navigation.
test("a detail route marks its section as the current page", async ({ page }) => {
  await login(page, "auditor");
  await page.goto("/app/investigations/00000000-0000-0000-0000-000000000000");
  const nav = page.getByRole("navigation", { name: "Main" });
  await expect(nav.getByRole("link", { name: "Security analyst" })).toHaveAttribute("aria-current", "page");
  await expect(nav.locator('[aria-current="page"]')).toHaveCount(1);
  await page.goto("/app");
  await expect(nav.getByRole("link", { name: "Overview" })).toHaveAttribute("aria-current", "page");
  await expect(nav.locator('[aria-current="page"]')).toHaveCount(1);
});

test("below 52rem the navigation is a disclosure and sign-out stays reachable", async ({ page }) => {
  await login(page, "auditor");
  await page.setViewportSize({ width: 390, height: 844 });
  const toggle = page.getByRole("button", { name: "Menu" });
  const nav = page.getByRole("navigation", { name: "Main" });
  await expect(toggle).toHaveAttribute("aria-expanded", "false");
  await expect(nav).toBeHidden();
  await expect(page.getByRole("button", { name: "Sign out" })).toBeVisible();
  await toggle.click();
  await expect(toggle).toHaveAttribute("aria-expanded", "true");
  await nav.getByRole("link", { name: "AI agent" }).click();
  await expect(page.getByRole("heading", { name: "AI agent", level: 1 })).toBeVisible();
  await expect(toggle).toHaveAttribute("aria-expanded", "false"); // closes after navigating
  await toggle.click();
  await page.keyboard.press("Escape");
  await expect(nav).toBeHidden();
  expect(await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)).toBeLessThanOrEqual(1);
  await page.setViewportSize({ width: 1280, height: 800 });
  await expect(toggle).toBeHidden();
  await expect(nav).toBeVisible();
});

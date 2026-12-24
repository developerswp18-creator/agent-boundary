import { expect, test, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";

const credFile = process.env.E2E_CREDENTIALS;
test.skip(!credFile, "E2E_CREDENTIALS not set: the operational suite needs the compose stack");

async function login(page: Page, role: string) {
  const rows = Object.fromEntries(readFileSync(credFile as string, "utf8").split("\n").filter(Boolean).map((l) => l.split("\t") as [string, string]));
  await page.goto("/login");
  await page.getByLabel("Username").fill(`dev-${role}`);
  await page.getByLabel("Password").fill(rows[`dev-${role}`] as string);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
}

async function deniedCallId(page: Page): Promise<string> {
  const evs = (await (await page.request.get("/v1/events?type=policy.decided&limit=500")).json()) as { call_id: string; payload: { outcome: string } }[];
  const denied = evs.find((e) => e.payload.outcome === "deny");
  expect(denied, "seeded data should contain a denied decision").toBeTruthy();
  return denied!.call_id;
}

test("call detail shows a failed re-evaluation and retries against the real API", async ({ page }) => {
  await login(page, "auditor");
  const id = await deniedCallId(page);
  // Failure injection: only the first re-evaluate request is answered with a 503 by the browser;
  // the retry goes to the real backend unchanged.
  let failed = 0;
  await page.route(`**/v1/calls/${id}/re-evaluate`, async (route) => {
    if (failed++ === 0) return route.fulfill({ status: 503, contentType: "application/json", body: JSON.stringify({ detail: { code: "unavailable", detail: "injected failure" } }) });
    return route.continue();
  });
  await page.goto(`/app/calls/${id}`);
  await page.getByRole("button", { name: "Re-evaluate stored decision input" }).click();
  // Scoped to the page content: Next.js renders its own empty route announcer (role=alert) outside #main.
  const content = page.locator("#main");
  const alert = content.getByRole("alert");
  await expect(alert).toBeVisible();
  await expect(page.getByTestId("reeval")).toHaveCount(0);
  await expect(alert).toHaveCount(1);
  await alert.getByRole("button", { name: "Try again" }).click();
  await expect(page.getByTestId("reeval")).toContainText(/reproduced|rejected by an argument guard/);
  await expect(content.getByRole("button", { name: "Try again" })).toHaveCount(0);
  await expect(alert).toHaveCount(0);
  expect(failed).toBe(2);
});

test("call detail never renders blank or null decision identifiers", async ({ page }) => {
  await login(page, "auditor");
  const id = await deniedCallId(page);
  const api = (await (await page.request.get(`/v1/calls/${id}`)).json()) as { decisions: { policy_version_id: string | null; ir_hash: string | null }[] };
  await page.goto(`/app/calls/${id}`);
  const pol = page.getByTestId("decision-policy");
  const ir = page.getByTestId("decision-ir");
  await expect(pol).toHaveCount(api.decisions.length);
  for (let i = 0; i < api.decisions.length; i++) {
    const d = api.decisions[i]!;
    await expect(pol.nth(i)).toHaveText(d.policy_version_id ?? "n/a");
    await expect(ir.nth(i)).toHaveText(d.ir_hash ? d.ir_hash.slice(0, 16) : "n/a");
  }
});

for (const width of [320, 360, 390, 1280]) {
  test(`overview chart fits ${width}px without clipping, overlap or page overflow`, async ({ page }) => {
    await page.setViewportSize({ width, height: 900 });
    await login(page, "auditor");
    await page.locator("#range").selectOption("7d");
    const bars = page.getByTestId("state-bar");
    test.skip((await bars.count()) === 0, "no calls in the seeded data");
    await expect(page.getByTestId("state-chart")).toHaveAttribute("data-layout", width < 480 ? "narrow" : "wide");
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    expect(overflow, "no page-level horizontal scroll").toBeLessThanOrEqual(0);
    const problems = await page.getByTestId("state-chart").evaluate((fig) => {
      const svg = fig.querySelector("svg")!.getBoundingClientRect();
      const out: string[] = [];
      for (const g of Array.from(fig.querySelectorAll('[data-testid="state-bar"]'))) {
        const l = g.querySelector('[data-part="label"]')!.getBoundingClientRect();
        const v = g.querySelector('[data-part="value"]')!.getBoundingClientRect();
        const s = g.getAttribute("data-state");
        if (l.left < svg.left - 0.5 || v.right > svg.right + 0.5) out.push(`${s}: text clipped`);
        if (l.right > v.left && l.bottom > v.top && v.bottom > l.top) out.push(`${s}: label overlaps value`);
        const fs = parseFloat(getComputedStyle(g.querySelector("text")!).fontSize) * (svg.width / (fig.querySelector("svg") as SVGSVGElement).viewBox.baseVal.width);
        if (fs < 12) out.push(`${s}: rendered font ${fs.toFixed(1)}px`);
      }
      return out;
    });
    expect(problems).toEqual([]);
    await bars.first().focus();
    await expect(bars.first()).toBeFocused();
    await expect(page.getByTestId("state-table")).toBeVisible();
  });
}
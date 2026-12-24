import AxeBuilder from "@axe-core/playwright";
import { expect, test } from "@playwright/test";

test("landing loads with product CTAs and calls no operational API (NR-04)", async ({ page }) => {
  const apiCalls: string[] = [];
  page.on("request", (r) => { if (new URL(r.url()).pathname.startsWith("/v1/")) apiCalls.push(r.url()); });
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("Control what autonomous agents");
  const hero = page.locator(".hero");
  await expect(hero.getByRole("link", { name: "Operator sign in" })).toHaveAttribute("href", "/login");
  await expect(hero.getByRole("link", { name: "Verify Evidence" })).toHaveAttribute("href", "/app/evidence/verify");
  await expect(page.getByRole("link", { name: "Source" })).toHaveCount(0);
  await expect(page.getByText("Illustrative visualization")).toHaveCount(0);
  await page.mouse.wheel(0, 4000);
  await page.waitForTimeout(500);
  expect(apiCalls).toEqual([]);
  expect(errors).toEqual([]);
});

test("capability cards show eight product capabilities with domain tags", async ({ page }) => {
  await page.goto("/");
  const items = page.locator(".modules li");
  await expect(items).toHaveCount(8);
  for (const tag of ["GATEWAY", "POLICY", "GUARDRAILS", "APPROVALS", "LEDGER", "VERIFIER", "ANALYST", "TELEMETRY"]) {
    await expect(page.locator(`.modules li[data-tag="${tag}"] .chip`)).toHaveText(tag);
  }
  for (const jargon of ["backend verified", "in progress", "planned", "Not started"]) {
    await expect(page.locator(".modules")).not.toContainText(jargon);
  }
  const footer = page.locator(".closing");
  await expect(footer.getByRole("link", { name: "Operator sign in" })).toHaveAttribute("href", "/login");
  await expect(footer.getByRole("link", { name: "Verify Evidence Offline" })).toHaveAttribute("href", "/app/evidence/verify");
});

test("reduced motion shows the static alternative with the same content (NR-01)", async ({ browser }) => {
  const ctx = await browser.newContext({ reducedMotion: "reduce" });
  const page = await ctx.newPage();
  await page.goto("/");
  await expect(page.locator(".stage")).toHaveAttribute("data-mode", "static");
  await expect(page.locator("canvas")).toHaveCount(0);
  await expect(page.getByRole("img", { name: /Diagram: an agent sends tool calls/ })).toBeVisible();
  await expect(page.getByRole("heading", { name: /Evidence you can check/ })).toBeVisible();
  await ctx.close();
});

test("without WebGL the static presentation is used (NR-02)", async ({ browser }) => {
  const ctx = await browser.newContext();
  await ctx.addInitScript(() => {
    const orig = HTMLCanvasElement.prototype.getContext;
    HTMLCanvasElement.prototype.getContext = function (this: HTMLCanvasElement, type: string, ...rest: unknown[]) {
      if (type === "webgl" || type === "webgl2" || type === "experimental-webgl") return null;
      return (orig as (...a: unknown[]) => unknown).call(this, type, ...rest) as never;
    } as typeof orig;
  });
  const page = await ctx.newPage();
  await page.goto("/");
  await expect(page.locator(".stage")).toHaveAttribute("data-mode", "static");
  await expect(page.getByRole("heading", { name: /Every capability an agent platform needs/ })).toBeVisible();
  await ctx.close();
});

test("animated scene mounts when WebGL is available and can be paused by keyboard (NR-03)", async ({ page }) => {
  await page.goto("/");
  const mode = await page.locator(".stage").getAttribute("data-mode");
  test.skip(mode !== "webgl", "WebGL is not available on this runner; the static path is covered above");
  await expect(page.getByTestId("scene-canvas")).toBeVisible();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Skip to content" })).toBeFocused();
  const pause = page.getByRole("button", { name: "Pause animation" });
  await pause.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("button", { name: "Resume animation" })).toBeVisible();
});

test("frame times while scrolling are measured and reported (NR-05, software rendering is not a claim)", async ({ page }) => {
  await page.goto("/");
  const mode = await page.locator(".stage").getAttribute("data-mode");
  test.skip(mode !== "webgl", "no WebGL on this runner");
  const stats = await page.evaluate(async () => {
    const deltas: number[] = [];
    let last = performance.now();
    const end = last + 3000;
    await new Promise<void>((resolve) => {
      const tick = (t: number) => { deltas.push(t - last); last = t; window.scrollBy(0, 40); if (t < end) requestAnimationFrame(tick); else resolve(); };
      requestAnimationFrame(tick);
    });
    deltas.sort((a, b) => a - b);
    return { n: deltas.length, p50: deltas[Math.floor(deltas.length * 0.5)], p95: deltas[Math.floor(deltas.length * 0.95)], tier: document.querySelector("[data-testid=scene-canvas]")?.getAttribute("data-tier") };
  });
  console.log(`BENCH NR-05 frame time: ${JSON.stringify(stats)} (headless Chromium on a CI runner)`);
  expect(stats.n).toBeGreaterThan(5);
});

test("narrative has no serious accessibility violations (NR-03)", async ({ page }) => {
  await page.goto("/");
  const res = await new AxeBuilder({ page }).disableRules(["color-contrast"]).analyze();
  const bad = res.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
  expect(bad.map((v) => `${v.id}: ${v.help}`)).toEqual([]);
});

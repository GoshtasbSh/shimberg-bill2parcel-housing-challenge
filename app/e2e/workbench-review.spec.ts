// Playwright checks for the review route (W3, W3c, W3d, W3e and M8) with a mocked API (page.route, synthetic bodies): axe (V31: zero
// violations of any impact under the V31 tags) in light and dark with each dialog open, a clean console, no page-level horizontal scroll at 1280, 390 and 320 px, and the
// decisions by keyboard alone (reviewer field, J/E keys on the rule list, the reject and commit dialogs: focus trap, Escape, focus back
// to the opener). Team lead 2026-11-23: rules are approved by default, so no Read box or Approve button exists live. Session F5 made it (WP2); it runs in both projects of playwright.config.ts.
import AxeBuilder from "@axe-core/playwright";
import { AXE_TAGS } from "./a11y-checks";
import { expect, test, type Page, type Route } from "@playwright/test";

const H1 = "1".repeat(64);
const H2 = "2".repeat(64);
const project = { id: "syn1", title: "Synthetic project", created_at: "2000-01-01T00:00:00Z", label: "synthetic", archived_run_ids: [], bill: { stored_name: "b.txt", original_name: "pasted text", kind: "text", url: null, bytes: 1, sha256: H1, uploaded_at: "2000-01-02T00:00:00Z", metadata: { bill_number: "SB 0", status: "filed" }, warnings: [] }, draft: { rules_id: "syn1", file: "d.yaml", hash: H1, compiled_at: "2000-01-03T00:00:00Z", log_file: "l.json" }, published_run_id: null, rules_versions: [], settings: { summary_enabled: true } };
const rule = (id: string, status: string, confidence: number) => ({ id, kind: "parameter", field: "synthetic_field", value: 4, unit: "synthetic unit", citation: { clause: "0(a)", line_start: 1, line_end: 2 }, confidence, status, note: `Synthetic rule ${id}`, evidence_quote: "a synthetic quote" });
function draft(rules: Array<ReturnType<typeof rule>>, hash = H1) {
  const counts: Record<string, number> = { pending: 0, approved: 0, edited: 0, rejected: 0 };
  for (const r of rules) counts[r.status] += 1;
  return { rules_file: { id: "syn1", title: "t", version: "0.0.2", changelog: [], source: { kind: "synthetic", status: "synthetic" }, scope: { applies_to: "state", jurisdictions: ["x"] }, scenario_type: "bill", rules }, hash, runnable: counts.pending === 0, problems: [], not_consumed: [], counts };
}
const PENDING = draft([rule("S-1", "approved", 0.5), rule("S-2", "pending", 0.2), rule("S-3", "pending", 0.6)]);
const DECIDED = draft([rule("S-1", "approved", 0.5), rule("S-2", "rejected", 0.2), rule("S-3", "edited", 0.6)]);

type Api = Record<string, unknown>;
const base = (d: unknown): Api => ({
  "GET /api/projects": [],
  "GET /api/projects/syn1": project,
  "GET /api/projects/syn1/draft": d,
  "GET /api/projects/syn1/rules": [],
  "GET /api/projects/syn1/runs": [],
  "GET /api/jobs": [],
  "GET /api/layers": [],
});

async function mockApi(page: Page, api: Api, writes: Array<{ key: string; body: unknown; client: string | null }> = []): Promise<void> {
  await page.route("**/api/**", async (route: Route) => {
    const req = route.request();
    const key = `${req.method()} ${new URL(req.url()).pathname}`;
    if (req.method() !== "GET") writes.push({ key, body: req.postDataJSON(), client: req.headers()["x-b2p-client"] ?? null });
    if (key in api) return route.fulfill({ status: req.method() === "POST" ? 201 : 200, json: api[key] });
    return route.fulfill({ status: 404, json: { code: "not_found", reason: "There is nothing at this address.", items: [] } });
  });
}
function consoleErrors(page: Page): string[] {
  const errs: string[] = [];
  page.on("console", (m) => (m.type() === "error" || m.type() === "warning") && !/Failed to load resource/.test(m.text()) && errs.push(m.text()));
  page.on("pageerror", (e) => errs.push(e.message));
  return errs;
}
const noHScroll = (page: Page) => page.evaluate(() => (document.scrollingElement?.scrollWidth ?? 0) <= (document.scrollingElement?.clientWidth ?? 0));
async function axeBad(page: Page): Promise<string[]> {
  const axe = await new AxeBuilder({ page }).withTags(AXE_TAGS).analyze();
  return axe.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).slice(0, 3).join(", ")}`);
}
/** Tab until the focused element matches, at most n presses (keyboard reach). */
async function tabTo(page: Page, match: (el: { tag: string; type: string; name: string; label: string }) => boolean, n = 60): Promise<void> {
  for (let i = 0; i < n; i++) {
    await page.keyboard.press("Tab");
    const el = await page.evaluate(() => {
      const a = document.activeElement as HTMLElement | null;
      return { tag: a?.tagName ?? "", type: a?.getAttribute("type") ?? "", name: (a?.textContent ?? "").trim(), label: a?.getAttribute("aria-label") ?? ((a as HTMLInputElement | null)?.labels?.[0]?.textContent ?? "") };
    });
    if (match(el)) return;
  }
  throw new Error("tabTo: target not reached by keyboard");
}

for (const theme of ["light", "dark"] as const) {
  test.describe(`review ${theme}`, () => {
    test.use({ colorScheme: theme });
    test("axe clean with each dialog open, console clean, no horizontal scroll at 1280, 390 and 320 px", async ({ page }, info) => {
      const errs = consoleErrors(page);
      await mockApi(page, base(PENDING));
      if (!info.project.name.startsWith("phone")) await page.setViewportSize({ width: 1280, height: 900 });
      await page.goto("/workbench/projects/syn1/review");
      await page.evaluate((t) => document.documentElement.setAttribute("data-theme", t), theme);
      await expect(page.locator("[aria-busy='true']")).toHaveCount(0);
      await expect(page.getByLabel("Reviewer name")).toBeVisible();
      expect(await axeBad(page)).toEqual([]);
      expect(await noHScroll(page)).toBe(true);
      await page.getByLabel("Reviewer name").fill("Synthetic Reviewer");
      for (const name of ["Reject S-2", "Edit S-2"]) {
        await page.getByRole("button", { name, exact: true }).click();
        await expect(page.getByRole("dialog")).toBeVisible();
        expect(await axeBad(page)).toEqual([]);
        expect(await noHScroll(page)).toBe(true);
        await page.keyboard.press("Escape");
        await expect(page.getByRole("dialog")).toHaveCount(0);
      }
      await page.setViewportSize({ width: 320, height: 800 });
      expect(await noHScroll(page)).toBe(true);
      expect(errs).toEqual([]);
    });
  });
}

// Team lead 2026-11-29: the one-scroll card list with its J/K/E keys is the phone layout; the desktop is the review by question.
test("keyboard (phone layout): reviewer by Tab, J moves the current rule, E opens Edit for it; no Approve or Read exists (approved by default)", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await mockApi(page, base(PENDING));
  await page.goto("/workbench/projects/syn1/review");
  await expect(page.getByLabel("Reviewer name")).toBeVisible();
  await tabTo(page, (e) => e.label === "Reviewer name");
  await page.keyboard.type("Keyboard Reviewer");
  await expect(page.getByRole("button", { name: /^Approve/ })).toHaveCount(0);
  await expect(page.getByRole("checkbox")).toHaveCount(0);
  await page.getByLabel("Rules, in bill order").focus();
  await page.keyboard.press("j");
  await expect(page.getByRole("article", { name: /S-2/ })).toHaveAttribute("aria-current", "true");
  await page.keyboard.press("e");
  await expect(page.getByRole("dialog", { name: /^Edit S-2/ })).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
});

test("keyboard: the reject dialog traps focus, needs a reason, closes on Escape and returns focus to Reject", async ({ page }) => {
  const writes: Array<{ key: string; body: unknown; client: string | null }> = [];
  await mockApi(page, { ...base(PENDING), "PATCH /api/projects/syn1/draft/rules/S-2": draft([rule("S-1", "approved", 0.5), rule("S-2", "rejected", 0.2), rule("S-3", "pending", 0.6)], H2) }, writes);
  await page.goto("/workbench/projects/syn1/review");
  await page.getByLabel("Reviewer name").fill("Keyboard Reviewer");
  const opener = page.getByRole("button", { name: "Reject S-2", exact: true });
  await opener.focus();
  await page.keyboard.press("Enter");
  const dialog = page.getByRole("dialog", { name: "Reject S-2?" });
  await expect(dialog).toHaveAttribute("aria-modal", "true");
  await expect(dialog.getByRole("button", { name: "Reject S-2" })).toBeDisabled();
  for (let i = 0; i < 12; i++) {
    await page.keyboard.press("Tab");
    expect(await dialog.evaluate((d) => d.contains(document.activeElement))).toBe(true);
  }
  await page.keyboard.press("Escape");
  await expect(dialog).toHaveCount(0);
  await expect(opener).toBeFocused();
  await page.keyboard.press("Enter");
  await dialog.getByRole("radio", { name: "Wrong scope" }).focus();
  await page.keyboard.press("Space");
  await dialog.getByRole("button", { name: "Reject S-2" }).focus();
  await page.keyboard.press("Enter");
  await expect.poll(() => writes.length).toBe(1);
  expect(writes[0].body).toEqual({ action: "reject", base_hash: H1, reviewer: "Keyboard Reviewer", reason: "Wrong scope" });
});

test("keyboard: the commit dialog proposes 1.0.0 and posts the exact body", async ({ page }, info) => {
  void info; // team lead 2026-11-23: the live phone page shows the same review bar with Commit
  const writes: Array<{ key: string; body: unknown; client: string | null }> = [];
  await mockApi(page, { ...base(DECIDED), "POST /api/projects/syn1/rules/commit": { version: "1.0.0", hash: H1, file: "rules/syn1-1.0.0.yaml", note: "n", committed_at: "2000-01-05T00:00:00Z", reviewer: "Keyboard Reviewer" } }, writes);
  await page.goto("/workbench/projects/syn1/review");
  await page.getByLabel("Reviewer name").fill("Keyboard Reviewer");
  await page.getByRole("button", { name: "Commit rules v1.0.0" }).focus();
  await page.keyboard.press("Enter");
  const dialog = page.getByRole("dialog", { name: "Commit rules v1.0.0" });
  await expect(dialog).toBeVisible();
  await dialog.getByLabel("Changelog note").focus();
  await page.keyboard.type("Synthetic first version.");
  await dialog.getByRole("button", { name: "Commit v1.0.0" }).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("status").filter({ hasText: "Committed rules v1.0.0." })).toBeVisible();
  expect(writes).toEqual([{ key: "POST /api/projects/syn1/rules/commit", body: { version: "1.0.0", note: "Synthetic first version.", reviewer: "Keyboard Reviewer", base_hash: H1, approve_pending: false }, client: "app" }]);
});

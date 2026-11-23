// The full workbench flow against the real API (E2E_API=1, re-seeded synthetic sample, no NaviGator settings): a new project, the
// fixture (gold) bill pasted and compiled by the fake replay provider, every rule reviewed one at a time, the version committed, the run
// checked and started, and W6 opened on the run the job made; a second visit to /workbench reopens the project. Session F5 made it (WP3).
// The W2b seeds: a non-fixture bill with no B2P_LLM_* set (no_model), and the port 8001 API whose base URL is a non-NaviGator host
// (model_config). The sample seed always holds one project, so only the first GET /api/projects is answered with []; nothing else is mocked.
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { expect, test, type Page } from "@playwright/test";
import { ports } from "../ports";

const HERE = dirname(fileURLToPath(import.meta.url));
const BILL = readFileSync(join(HERE, "..", "..", "..", "engine", "tests", "fixtures", "compiler", "bills", "synthetic-adu.txt"), "utf8");

/** The seed always holds a project, so the first GET /api/projects answers [] (the empty entry); every later call is the real API. */
async function emptyOnce(page: Page): Promise<void> {
  let first = true;
  await page.route("**/api/projects", async (route) => {
    if (first && route.request().method() === "GET") {
      first = false;
      return route.fulfill({ status: 200, json: [] });
    }
    return route.fallback();
  });
}
async function newProject(page: Page, title: string): Promise<string> {
  await page.goto("/workbench");
  await page.getByLabel("Project title").fill(title);
  await page.getByRole("button", { name: "Create project" }).click();
  // V28 BN-4: a new project lands on its draft page (W2), where the bill goes first (QA 2026-11-23: the spec predated BN-4).
  await expect(page).toHaveURL(/\/workbench\/projects\/[^/]+\/draft$/);
  return new URL(page.url()).pathname.split("/").slice(-2)[0];
}
async function pasteBill(page: Page, id: string, text: string): Promise<void> {
  await page.goto(`/workbench/projects/${id}/draft`);
  await page.getByLabel("Bill text").fill(text);
  await page.getByRole("button", { name: "Add the bill" }).click();
  await expect(page.getByRole("button", { name: "Draft rules with AI" })).toBeVisible();
}

test("new project -> fixture bill -> fake compile -> review -> commit -> check -> run -> results; a second visit reopens it", async ({ page }) => {
  test.setTimeout(180_000);
  await emptyOnce(page);
  const hosts = new Set<string>();
  page.on("request", (r) => hosts.add(new URL(r.url()).host));

  const title = `F5 flow ${Date.now()}`;
  const id = await newProject(page, title);

  // Bill and compile: the gold bill's bytes select the fake replay provider (provider_for), so no provider call leaves the API.
  await pasteBill(page, id, BILL);
  const logResponse = page.waitForResponse((r) => r.url().endsWith(`/api/projects/${id}/compile/log`) && r.status() === 200);
  await page.getByRole("button", { name: "Draft rules with AI" }).click();
  const log = (await (await logResponse).json()) as { provider: string; model: string };
  expect(log.provider).toBe("fake");
  await expect(page.getByText("Score each rule")).toBeVisible({ timeout: 30_000 });
  await page.goto(`/workbench/projects/${id}`);
  await expect(page.getByText(/^\d+ drafted by fake replay · /)).toBeVisible();

  // Review: one rule at a time under a named reviewer, then commit v1.0.0.
  await page.goto(`/workbench/projects/${id}/review`);
  await page.getByLabel("Reviewer name").fill("E2E Reviewer");
  for (let i = 0; i < 40; i++) {
    if (await page.getByText("Every rule is decided.").isVisible()) break;
    const read = page.getByRole("checkbox", { name: /Read/ }).first();
    await read.check();
    await page.getByRole("button", { name: "Approve" }).first().click();
    await expect(page.getByText(new RegExp(`^${i + 1} of \\d+ decided$`))).toBeVisible();
  }
  await expect(page.getByText("Every rule is decided.")).toBeVisible();
  await page.getByRole("button", { name: "Commit rules v1.0.0" }).click();
  const dialog = page.getByRole("dialog", { name: "Commit rules v1.0.0" });
  await dialog.getByLabel("Changelog note").fill("E2E flow: every rule approved one at a time.");
  await dialog.getByRole("button", { name: "Commit v1.0.0" }).click();
  await expect(page.getByText("Committed rules v1.0.0.")).toBeVisible();

  // Check and run, then W6 on the job's run_id.
  await page.getByRole("navigation", { name: "Project sections" }).getByRole("link", { name: /Check and run/ }).click();
  await expect(page.getByRole("heading", { level: 1, name: "Check your run before you start" })).toBeVisible();
  await expect(page.getByText(/^v1\.0\.0 committed · hash [0-9a-f]{7}$/)).toBeVisible();
  await page.getByRole("button", { name: "Start run" }).click();
  await expect(page).toHaveURL(new RegExp(`/workbench/projects/${id}/runs/[^/]+$`), { timeout: 120_000 });
  await expect(page.getByText(/homes; in 8 of 10 futures between /)).toBeVisible();
  // V30 (lead 2026-11-16): no backtest has run on this run, so no backtest stamp is claimed (the spec predated V30, QA 2026-11-23).
  await expect(page.getByText(/backtest (not )?passed/i)).toHaveCount(0);

  // Second visit: the V28 dashboard lists the bills; its Open link reopens this project.
  await page.goto("/workbench");
  await page.getByRole("link", { name: `Open ${title}` }).click();
  await expect(page).toHaveURL(new RegExp(`/workbench/projects/${id}$`));
  // Zero provider calls: the browser spoke only to the app, and the compile ran on the replay provider.
  expect([...hosts]).toEqual([`127.0.0.1:${ports().preview}`]);
});

test("W2b no_model: a non-fixture bill with no B2P_LLM_* set is refused before any job, with the API's reason", async ({ page }) => {
  await emptyOnce(page);
  const id = await newProject(page, `F5 no_model ${Date.now()}`);
  await pasteBill(page, id, "Synthetic e2e text that is no fixture bill.");
  const refusal = page.waitForResponse((r) => r.url().endsWith(`/api/projects/${id}/compile`) && r.request().method() === "POST");
  await page.getByRole("button", { name: "Draft rules with AI" }).click();
  const res = await refusal;
  expect(res.status()).toBe(409);
  const body = (await res.json()) as { code: string; reason: string };
  expect(body.code).toBe("no_model");
  await expect(page.getByRole("alert")).toContainText(body.reason);
});

test("W2b model_config: a non-NaviGator base URL is refused with the API's reason (API on port 8001)", async ({ page }) => {
  // Every /api call goes to the port 8001 API (its own workspace); nothing is answered by the test.
  await page.route("**/api/**", async (route) => {
    const u = new URL(route.request().url());
    u.host = `127.0.0.1:${ports().api2}`;
    await route.fulfill({ response: await route.fetch({ url: u.toString() }) });
  });
  const id = await newProject(page, `F5 model_config ${Date.now()}`);
  await pasteBill(page, id, "Synthetic e2e text for the model_config seed.");
  const refusal = page.waitForResponse((r) => r.url().endsWith(`/api/projects/${id}/compile`) && r.request().method() === "POST");
  await page.getByRole("button", { name: "Draft rules with AI" }).click();
  const res = await refusal;
  expect(res.status()).toBe(409);
  const body = (await res.json()) as { code: string; reason: string };
  expect(body.code).toBe("model_config");
  await expect(page.getByRole("alert")).toContainText(body.reason);
});

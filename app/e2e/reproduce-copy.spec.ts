// The D7/M12 terminal Copy on the production build (review round 1, B3; the team lead's condition for shipping Copy): the clipboard
// holds exactly the command lines the page shows, one per line, with no "$ " prompt and no command output. Session F2 made it (WP2).
import { expect, test } from "@playwright/test";

const RUN = "cafe".repeat(16); // the synthetic FixtureSource run (app/src/data/fixtureSource.ts SYNTHETIC_RUNS.ok)

test("Copy writes exactly the shown commands to the clipboard", async ({ page, context, browserName }) => {
  test.skip(browserName !== "chromium", "clipboard permissions are Chromium-only here");
  await context.grantPermissions(["clipboard-read", "clipboard-write"]);
  await page.goto(`/fl/hb9999/9999/reproduce?run_hash=${RUN}`);
  const lines = page.locator(".pg-term-line:not(.out)");
  await expect(lines.first()).toBeVisible();
  const shown = (await lines.allTextContents()).map((t) => t.replace(/^\$ /, ""));
  expect(shown.length).toBeGreaterThan(0);
  await page.getByRole("button", { name: "Copy" }).click();
  const clip = await page.evaluate(() => navigator.clipboard.readText());
  expect(clip).toBe(shown.join("\n"));
  expect(clip).not.toContain("$ ");
  expect(clip).toContain("git clone https://github.com/GoshtasbSh/shimberg-bill2parcel-housing-challenge\ncd shimberg-bill2parcel-housing-challenge");
});

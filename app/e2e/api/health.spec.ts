// API smoke test through the preview proxy: the page origin's /api/health reaches the API, so HostGuard accepts the forwarded Host.
// Session F1 made it (WP3, App-to-API wiring); it runs only with E2E_API=1 (the "api" project in playwright.config.ts).
import { expect, test } from "@playwright/test";

test("GET /api/health through the preview origin", async ({ page, request, baseURL }) => {
  const res = await request.get(`${baseURL}/api/health`);
  expect(res.status(), await res.text()).toBe(200);
  // The browser itself calls only its own origin.
  await page.goto("/");
  const status = await page.evaluate(async () => (await fetch("/api/health")).status);
  expect(status).toBe(200);
});

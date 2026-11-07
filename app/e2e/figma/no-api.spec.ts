// The figma Vite mode never calls the API: zero requests to /api on the gallery, the focus-all state and every built frame's route.
// Session F1 made it (WP3, App-to-API wiring); the figma server has no API behind it, so any call would also fail loudly.
import { expect, test } from "@playwright/test";
import { loadRoutes, loadScope, packPresent, frameUrl } from "./lib/pack.ts";

test("zero /api requests in figma mode", async ({ page }) => {
  const calls: string[] = [];
  page.on("request", (req) => {
    if (new URL(req.url()).pathname.startsWith("/api")) calls.push(req.url());
  });
  const urls = ["/", "/gallery", "/gallery?figma-state=focus-all"];
  if (packPresent()) {
    const routes = loadRoutes();
    for (const e of loadScope().entries.filter((x) => x.state === "check")) {
      const r = routes.get(e.slug);
      if (r) urls.push(frameUrl(r));
    }
  }
  for (const u of urls) {
    await page.goto(u);
    await page.waitForLoadState("networkidle");
  }
  expect(calls).toEqual([]);
});

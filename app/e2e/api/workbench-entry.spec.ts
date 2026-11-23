// The WP1 end-to-end flow against the real API (E2E_API=1, re-seeded synthetic sample): /workbench on an empty project list shows the New
// project form, which POSTs /projects and lands on the draft page (W2) of the new id (V28 BN-4); a second visit to /workbench reopens that project. Session F5 made it (WP1).
// The sample seed always holds one project, so the first GET /api/projects alone is answered with [] here; every other call is the real API.
import { expect, test } from "@playwright/test";

test("empty /workbench -> New project -> POST /projects -> the draft page (W2) of the new id; a second visit reopens it", async ({ page }) => {
  let first = true;
  await page.route("**/api/projects", async (route) => {
    if (first && route.request().method() === "GET") {
      first = false;
      return route.fulfill({ status: 200, json: [] });
    }
    return route.continue();
  });
  const posts: Array<{ headers: Record<string, string>; body: string | null }> = [];
  page.on("request", (r) => {
    if (r.method() === "POST" && new URL(r.url()).pathname === "/api/projects") posts.push({ headers: r.headers(), body: r.postData() });
  });

  await page.goto("/workbench");
  const title = `F5 e2e ${Date.now()}`;
  await page.getByLabel("Project title").fill(title);
  await page.getByRole("button", { name: "Create project" }).click();
  // V28 BN-4: a new project lands on its draft page (W2); the project title is in the sidebar switcher (QA 2026-11-23).
  await expect(page).toHaveURL(/\/workbench\/projects\/[^/]+\/draft$/);
  const id = new URL(page.url()).pathname.split("/").slice(-2)[0];
  await expect(page.getByText(title).first()).toBeVisible();
  expect(posts).toHaveLength(1);
  expect(posts[0].headers["x-b2p-client"]).toBe("app");
  expect(JSON.parse(posts[0].body ?? "{}")).toEqual({ title });

  // V28 dashboard: a second visit lists the bills; its Open link reopens this project (QA 2026-11-23: the spec predated the dashboard).
  await page.goto("/workbench");
  await page.getByRole("link", { name: `Open ${title}` }).click();
  await expect(page).toHaveURL(new RegExp(`/workbench/projects/${id}$`));
  await expect(page.getByRole("heading", { level: 1, name: title })).toBeVisible();
});

test("a title the API refuses shows its 422 reason and items as written", async ({ page }) => {
  await page.route("**/api/projects", (route) => (route.request().method() === "GET" ? route.fulfill({ status: 200, json: [] }) : route.continue()));
  await page.goto("/workbench");
  await page.getByLabel("Project title").fill("bad‮title");
  await page.getByRole("button", { name: "Create project" }).click();
  const alert = page.getByRole("alert");
  await expect(alert).toContainText("The request is not valid.");
  await expect(alert).toContainText("control or text direction characters");
});

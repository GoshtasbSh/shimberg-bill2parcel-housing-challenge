// The workbench login end to end (Session V23, lead GO on item 4): against the real API with a test-only credential file in a temp
// folder (playwright.login.config.ts), a refused page links to /workbench?login, a wrong password shows one generic message and an
// empty field, a right one returns to the asked page with an HttpOnly session cookie, an outside ?next= is never followed, nothing
// lands in web storage, log out ends the session, and axe finds no violation at 1440 and 390 px. Session V31-login added the signed-out
// (no Log out) and aria-invalid checks.
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { AXE_TAGS } from "../a11y-checks";

// The test-only credential e2e/login/serve_api.py hashes into the temp credential file.
const USER = "e2e-tester";
const PASSWORD = "e2e-test-only-password";

async function logIn(page: Page, password: string): Promise<void> {
  await page.getByLabel("User name").fill(USER);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Log in", exact: true }).click();
}

test("a refused workbench page links to the login, which returns to it once logged in", async ({ page, context }) => {
  await page.goto("/workbench");
  await expect(page.getByText("Log in to use this workbench.")).toBeVisible();
  await page.getByRole("link", { name: "Log in", exact: true }).click();
  await expect(page).toHaveURL(/\/workbench\?login&next=%2Fworkbench$/);

  await logIn(page, "not-the-password");
  await expect(page.getByRole("alert")).toHaveText("The user name or password is wrong.");
  await expect(page.getByLabel("Password")).toHaveValue("");

  await logIn(page, PASSWORD);
  await expect(page).toHaveURL(/\/workbench$/);
  await expect(page.getByRole("heading", { level: 1, name: "Bills" })).toBeVisible(); // the dashboard's own data came back
  await expect(page.getByText("Log in to use this workbench.")).toHaveCount(0);
  const cookie = (await context.cookies()).find((c) => c.name === "b2p_session");
  expect(cookie?.httpOnly).toBe(true);
  expect(cookie?.sameSite).toBe("Strict");
  const stored = await page.evaluate(() => JSON.stringify([{ ...localStorage }, { ...sessionStorage }]));
  expect(stored).not.toContain(PASSWORD);
});

test("an outside return target is never followed", async ({ page }) => {
  for (const next of ["//evil.example/workbench", "https://evil.example/", "/\\evil.example"]) {
    await page.goto(`/workbench?login&next=${encodeURIComponent(next)}`);
    await logIn(page, PASSWORD);
    await expect(page).toHaveURL(/^http:\/\/127\.0\.0\.1:\d+\/workbench$/);
  }
});

test("log out ends the session", async ({ page }) => {
  await page.goto("/workbench?login");
  await logIn(page, PASSWORD);
  await expect(page).toHaveURL(/\/workbench$/);
  await page.goto("/workbench?login");
  await page.getByRole("button", { name: "Log out" }).click();
  await expect(page.getByRole("status")).toHaveText("You are logged out.");
  await page.goto("/workbench");
  await expect(page.getByText("Log in to use this workbench.")).toBeVisible();
});

test("axe finds no violation on the login page and its wrong-login state", async ({ page }) => {
  await page.goto("/workbench?login");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  expect((await new AxeBuilder({ page }).withTags(AXE_TAGS).analyze()).violations).toEqual([]);
  await logIn(page, "not-the-password");
  await expect(page.getByRole("alert")).toBeVisible();
  expect((await new AxeBuilder({ page }).withTags(AXE_TAGS).analyze()).violations).toEqual([]);
});

// Session V31-login: signed out, the login page has no Log out button; a wrong login marks both fields aria-invalid and describes them
// by the alert, focus stays on the emptied password, and an edit clears the marks; axe stays clean in light and dark.
for (const scheme of ["light", "dark"] as const) {
  test(`signed out: no Log out; a wrong login marks the fields invalid until edited; axe clean (${scheme})`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: scheme });
    await page.goto("/workbench?login");
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await page.waitForLoadState("networkidle");
    await expect(page.getByRole("button", { name: "Log out" })).toHaveCount(0);
    await logIn(page, "not-the-password");
    const alert = page.getByRole("alert");
    await expect(alert).toHaveText("The user name or password is wrong.");
    const id = await alert.getAttribute("id");
    for (const label of ["User name", "Password"]) {
      await expect(page.getByLabel(label)).toHaveAttribute("aria-invalid", "true");
      await expect(page.getByLabel(label)).toHaveAttribute("aria-describedby", id ?? "missing");
    }
    await expect(page.getByLabel("Password")).toBeFocused();
    expect((await new AxeBuilder({ page }).withTags(AXE_TAGS).analyze()).violations).toEqual([]);
    await page.keyboard.type("a");
    for (const label of ["User name", "Password"]) await expect(page.getByLabel(label)).not.toHaveAttribute("aria-invalid");
  });
}

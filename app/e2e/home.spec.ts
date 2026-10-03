// End-to-end smoke test: the built home page loads cleanly in each viewport project.
// Session 00 made it; it checks for console errors, page errors and horizontal scroll.
import { expect, test } from "@playwright/test";

test("home page loads without console errors and without horizontal scroll", async ({ page }) => {
  const consoleErrors: string[] = [];
  const pageErrors: string[] = [];
  page.on("console", (message) => {
    if (message.type() === "error") consoleErrors.push(message.text());
  });
  page.on("pageerror", (error) => pageErrors.push(error.message));

  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1, name: "Bill2Parcel" })).toBeVisible();

  const fitsViewport = await page.evaluate(
    () => document.documentElement.scrollWidth <= window.innerWidth,
  );
  expect(fitsViewport).toBe(true);
  expect(consoleErrors).toEqual([]);
  expect(pageErrors).toEqual([]);
});

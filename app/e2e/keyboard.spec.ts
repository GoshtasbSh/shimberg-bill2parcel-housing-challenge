// Keyboard-only checks of the gallery: Tab reaches every control, and Enter, Space or Escape operate the main ones.
// Session 09; reachability is measured by pressing Tab and marking each element that receives focus.
import { expect, test, type Page } from "@playwright/test";

async function open(page: Page): Promise<void> {
  await page.goto("/gallery");
  await expect(page.getByRole("heading", { level: 1, name: "Gallery" })).toBeVisible();
  await page.evaluate(() => document.fonts.ready);
}

const isPhone = (page: Page): boolean => (page.viewportSize()?.width ?? 0) <= 480;

test("keyboard only: every control is reachable with Tab and operable with Enter or Space", async ({ page }) => {
  await open(page);

  // Reachable: Tab visits every visible control.
  const wanted = await page.evaluate(() => {
    const sel = "button:not([disabled]), a[href], [role='button'][tabindex]";
    const list = [...document.querySelectorAll<HTMLElement>(sel)].filter((el) => !el.closest("[inert]") && el.getClientRects().length > 0);
    list.forEach((el) => el.removeAttribute("data-kb-seen"));
    return list.length;
  });
  expect(wanted).toBeGreaterThan(20);
  for (let i = 0; i < wanted + 12; i += 1) {
    await page.keyboard.press("Tab");
    await page.evaluate(() => document.activeElement?.setAttribute("data-kb-seen", "1"));
  }
  const missed = await page.evaluate(() => {
    const sel = "button:not([disabled]), a[href], [role='button'][tabindex]";
    return [...document.querySelectorAll<HTMLElement>(sel)]
      .filter((el) => !el.closest("[inert]") && el.getClientRects().length > 0 && !el.hasAttribute("data-kb-seen"))
      .map((el) => `${el.tagName.toLowerCase()} ${(el.getAttribute("aria-label") ?? el.textContent ?? "").trim().slice(0, 40)}`);
  });
  expect(missed).toEqual([]);

  // Operable: Enter on a county row selects it.
  const row = page.getByTestId("g-county-list").getByRole("button", { name: /Hillsborough/ });
  await row.focus();
  await page.keyboard.press("Enter");
  await expect(page.getByText("Selected county: Hillsborough")).toBeVisible();

  // Operable: Space on the segmented control and on the chart toggle.
  const list = page.getByRole("region", { name: "Buttons, selectors and status" }).getByRole("group").getByRole("button", { name: "List", exact: true });
  await list.focus();
  await page.keyboard.press("Space");
  await expect(list).toHaveAttribute("aria-pressed", "true");
  const chartToggle = page.locator(".chart-frame button").first();
  await chartToggle.focus();
  const before = await chartToggle.getAttribute("aria-pressed");
  await page.keyboard.press("Space");
  await expect(chartToggle).not.toHaveAttribute("aria-pressed", before ?? "");

  // Operable: Enter on the theme toggle flips the theme and keeps focus.
  const toggle = page.getByRole("button", { name: "Toggle light and dark theme" }).first();
  await toggle.focus();
  await page.keyboard.press("Enter");
  const first = await page.evaluate(() => document.documentElement.getAttribute("data-theme"));
  await page.keyboard.press("Enter");
  const second = await page.evaluate(() => document.documentElement.getAttribute("data-theme"));
  expect(first).not.toBe(second);
  await expect(toggle).toBeFocused();

  // Operable on the phone: the sheet handle cycles with Enter and Escape collapses.
  if (isPhone(page)) {
    const sheet = page.getByTestId("sheet");
    const handle = sheet.getByRole("button", { name: /Resize sheet/ });
    await handle.focus();
    await page.keyboard.press("Enter");
    await expect(sheet).toHaveAttribute("data-snap", "half");
    await page.keyboard.press("Enter");
    await expect(sheet).toHaveAttribute("data-snap", "full");
    await page.keyboard.press("Escape");
    await expect(sheet).toHaveAttribute("data-snap", "collapsed");
    await expect(handle).toBeFocused();
  }
});

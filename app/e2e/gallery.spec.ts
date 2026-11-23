// End-to-end checks of the /gallery route: clean console, no sideways scroll, 44 px targets on the phone, the right chrome per width, sheet snaps, theme toggle.
// Session 09; the 44 px rule skips map counties, which are small by nature and have list rows as the touch alternative. Session V31
// exempts the hidden skip link while unfocused and checks it is at least 44 px tall once focused.
import { expect, test, type Page } from "@playwright/test";

const PHONE_MAX = 480;

async function open(page: Page): Promise<void> {
  await page.goto("/gallery");
  await expect(page.getByRole("heading", { level: 1, name: "Gallery" })).toBeVisible();
  await page.evaluate(() => document.fonts.ready);
}

function isPhone(page: Page): boolean {
  return (page.viewportSize()?.width ?? 0) <= PHONE_MAX;
}

test("gallery at 1440 and 390 has zero console errors", async ({ page }) => {
  const problems: string[] = [];
  page.on("console", (m) => {
    if (m.type() === "error") problems.push(m.text());
  });
  page.on("pageerror", (e) => problems.push(e.message));
  await open(page);
  await page.getByRole("button", { name: "Toggle light and dark theme" }).first().click();
  expect(problems).toEqual([]);
});

test("no horizontal scroll at 390", async ({ page }) => {
  test.skip(!isPhone(page), "only the phone viewport has this rule");
  await open(page);
  const fits = await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth);
  expect(fits).toBe(true);
});

test("every interactive element is at least 44px tall at 390", async ({ page }) => {
  test.skip(!isPhone(page), "only the phone viewport has this rule");
  await open(page);
  const small = await page.evaluate(() => {
    const found: string[] = [];
    for (const el of document.querySelectorAll<HTMLElement>("button, a[href], input, select, summary, [role='button']")) {
      if (el.closest("svg") || el.closest("[inert]")) continue;
      // V31: the skip link is visually hidden (1 x 1 px, .sr) until it has focus; its focused size is checked below.
      if (el.matches("a.skip") && document.activeElement !== el) continue;
      const box = el.getBoundingClientRect();
      if (box.width === 0 || box.height === 0) continue;
      if (box.height < 43.5) found.push(`${el.tagName.toLowerCase()} "${(el.getAttribute("aria-label") ?? el.textContent ?? "").trim().slice(0, 40)}" ${Math.round(box.height)}px`);
    }
    return found;
  });
  expect(small).toEqual([]);
  // V31: once focused, the skip link is a full 44 px target too.
  await page.locator("a.skip").focus();
  const focused = await page.locator("a.skip").boundingBox();
  expect(focused?.height ?? 0, "focused skip link height").toBeGreaterThanOrEqual(43.5);
});

test("phone chrome shows at 390 and desktop chrome at 1440", async ({ page }) => {
  await open(page);
  const phone = isPhone(page);
  await expect(page.getByTestId("g-phone-chrome")).toHaveCount(phone ? 1 : 0);
  await expect(page.getByTestId("g-rail")).toHaveCount(phone ? 0 : 1);
  if (phone) await expect(page.getByTestId("g-phone-chrome")).toBeVisible();
  else await expect(page.getByTestId("g-rail")).toBeVisible();
  await expect(page.getByTestId("g-topbar")).toBeVisible();
});

test("sheet snaps collapsed, half, full", async ({ page }) => {
  test.skip(!isPhone(page), "the sheet exists only on the phone");
  await open(page);
  const sheet = page.getByTestId("sheet");
  const handle = sheet.getByRole("button", { name: /Resize sheet/ });
  await expect(sheet).toHaveAttribute("data-snap", "collapsed");
  await handle.click();
  await expect(sheet).toHaveAttribute("data-snap", "half");
  await handle.click();
  await expect(sheet).toHaveAttribute("data-snap", "full");
  await handle.click();
  await expect(sheet).toHaveAttribute("data-snap", "collapsed");
});

test("theme toggle flips the whole gallery", async ({ page }) => {
  await open(page);
  const surface = (): Promise<string> => page.evaluate(() => getComputedStyle(document.body).backgroundColor);
  const before = await surface();
  const toggle = page.getByRole("button", { name: "Toggle light and dark theme" }).first();
  await toggle.click();
  const after = await surface();
  expect(after).not.toBe(before);
  const theme = await page.evaluate(() => document.documentElement.getAttribute("data-theme"));
  expect(["light", "dark"]).toContain(theme);
  await toggle.click();
  expect(await surface()).toBe(before);
});

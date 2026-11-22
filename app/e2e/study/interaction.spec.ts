import { readFile } from "node:fs/promises";
import { expect, test } from "@playwright/test";

for (const width of [1280, 390, 320]) {
  for (const theme of ["light", "dark"]) {
    test(`fixture study at ${width}px in ${theme}`, async ({ page }) => {
      await page.setViewportSize({ width, height: 844 });
      await page.emulateMedia({ colorScheme: theme as "light" | "dark" });
      const errors: string[] = [];
      page.on("pageerror", (error) => errors.push(error.message));
      page.on("console", (message) => {
        if (message.type() === "error") errors.push(message.text());
      });
      await page.goto("/");
      await expect(page.locator(".fixture-banner").first()).toBeVisible();
      await expect(page.getByRole("region", { name: "Click study" })).toHaveCount(0);
      await expect(page.getByRole("heading", { name: "Builder response" })).toHaveCount(0);
      expect(await page.evaluate(() => sessionStorage.getItem("b2p.study.v1"))).toBeNull();

      await page.goto("/?study=1&private=never-record-this");
      await expect(page.locator(".fixture-banner").first()).toBeVisible();
      await expect(page.locator("html")).not.toHaveAttribute("data-figma-gate");
      const study = page.getByRole("region", { name: "Click study" });
      await study.getByRole("button", { name: "Start task" }).click();
      const builder = page.getByRole("region", { name: "Builder response" });
      await builder.getByRole("link", { name: "Open the answer and the map" }).click();
      await expect(page.locator(".fixture-banner").first()).toBeVisible();
      await expect(page.locator("[data-study-answer^='T1:']").first()).toBeVisible();
      await page.locator("[data-study-answer^='T1:']").first().scrollIntoViewIfNeeded();
      await expect.poll(async () => (await page.evaluate(() => sessionStorage.getItem("b2p.study.v1"))) ?? "").toContain('"type":"answer"');
      await study.getByRole("button", { name: "State answer status" }).click();
      await study.getByLabel("Answer status").selectOption("synthetic");
      const notes = study.getByLabel("Optional notes");
      await expect(notes).toHaveAccessibleDescription("Do not type your name or contact details.");
      await notes.fill("never-record-this");
      await study.getByRole("button", { name: "Record answer" }).click();
      const download = page.waitForEvent("download");
      await study.getByRole("button", { name: "Export log" }).click();
      const saved = await download;
      expect(saved.suggestedFilename()).toBe("bill2parcel-study.json");
      const raw = await readFile((await saved.path())!, "utf8");
      expect(raw).not.toContain("never-record-this");
      expect(raw).not.toMatch(/"ip"|"userAgent"|"href"|"url"/i);
      const { events } = JSON.parse(raw);
      expect(events.map((event: { type: string }) => event.type)).toEqual(
        expect.arrayContaining(["route", "focus", "click", "start", "answer", "response"]),
      );
      expect(events).toContainEqual(expect.objectContaining({ type: "response", choice: "synthetic" }));
      expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(width);
      expect(errors).toEqual([]);
    });
  }
}

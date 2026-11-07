// Tests for the "No UF account?" card (D-4.11 free path): short plain copy with the UF limit, a link to the hand-written rules
// docs, kit components and tokens only (no raw hex), and the confidence label rule (A2-4): app/src never shows "confidence" without
// the vocab gloss. Session V09 made them (WP3); the app has no compile or workbench entry yet, so the card ships as a kit component.
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { HAND_WRITTEN_DOCS, NoUfAccountCard } from "./NoUfAccountCard";

const SRC = join(__dirname, "..");

function files(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    return statSync(path).isDirectory() ? files(path) : /\.(ts|tsx)$/.test(name) ? [path] : [];
  });
}

describe("NoUfAccountCard", () => {
  it("names the UF limit and the free hand-written path in plain words", () => {
    render(<NoUfAccountCard />);
    expect(screen.getByRole("heading", { name: "No UF account?" })).toBeTruthy();
    const text = document.body.textContent ?? "";
    expect(text).toContain("Drafting rules from bill text uses UF NaviGator and needs a UF account.");
    expect(text).toContain("Everything else, including a new bill written by hand, runs without it.");
    expect(text).toContain("needs a named reviewer");
    expect(text.split(/\s+/).length).toBeLessThan(60);
    expect(text).not.toMatch(/\u2014/);
  });

  it("links to the hand-written rules docs", () => {
    render(<NoUfAccountCard />);
    const link = screen.getByRole("link", { name: "Write rules by hand" });
    expect(link.getAttribute("href")).toBe(HAND_WRITTEN_DOCS);
    expect(HAND_WRITTEN_DOCS).toMatch(/docs\/hand-written-rules\.md$/);
  });

  it("takes a docs link from the caller", () => {
    render(<NoUfAccountCard docsHref="/help/hand-written" />);
    expect(screen.getByRole("link", { name: "Write rules by hand" }).getAttribute("href")).toBe("/help/hand-written");
  });

  it("uses the kit card and no raw colour", () => {
    const { container } = render(<NoUfAccountCard />);
    expect(container.querySelector(".card")).toBeTruthy();
    const src = readFileSync(join(__dirname, "NoUfAccountCard.tsx"), "utf8");
    expect(src).not.toMatch(/#[0-9a-fA-F]{3,8}\b/);
    expect(src).not.toMatch(/rgb\(|hsl\(/);
  });
});

describe("confidence label (A2-4)", () => {
  it("app/src shows the model confidence only with its vocab gloss, never beside the measured score", () => {
    const generated = new Set(["types.ts", "figure.ts", "vocab.ts"]);
    const offenders = files(SRC)
      .filter((p) => !generated.has(p.split("/").pop() ?? "") && !p.endsWith(".test.ts") && !p.endsWith(".test.tsx"))
      .filter((p) => /confidence/i.test(readFileSync(p, "utf8")))
      .filter((p) => !readFileSync(p, "utf8").includes('vocabGloss("terms", "confidence")'));
    expect(offenders).toEqual([]);
  });
});

// Text decoration capture plants (F5r, project lead ruling A, 2026-11-08): the capture (lib/capture.ts, same code as lib/render.ts) must
// let a decorated text through when its ::first-letter and ::first-line add nothing (text-decoration-line is not inherited, so they
// compute none), and must still report a pseudo-element that adds its own decoration. Session F5r made it on a real stamp specimen.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "@playwright/test";
import { textColourMisses, type TextFill } from "./lib/checks.ts";
import { captureSpecimen, type Comp } from "./lib/capture.ts";
import { FIGMA_DIR, packPresent } from "./lib/pack.ts";

const reg = JSON.parse(readFileSync(join(FIGMA_DIR, "components.json"), "utf8")) as { components: Comp[] };
const stamp = reg.components.find((x) => x.name === "stamp") as Comp;

/** The Figma fill the check would compare against: the captured colours, with the given decoration on every segment. */
const fillOf = (colours: Array<{ text: string; rgba: TextFill["rgba"] }>, decoration?: TextFill["decoration"]): TextFill[] =>
  colours.map((c) => ({ text: c.text, rgba: c.rgba, token: null, ...(decoration ? { decoration } : {}) }));

test("decoration capture: struck text with plain pseudo-elements passes against a Figma STRIKETHROUGH fill", async ({ browser }) => {
  test.skip(!packPresent(), "figma-diff: design pack absent");
  const cap = await captureSpecimen(browser, stamp, "light", (n) => n.querySelectorAll("*").forEach((e) => (e as HTMLElement).style.setProperty("text-decoration-line", "line-through")));
  const run = cap.runs.find((r) => r.colours?.length);
  expect(run, "a text run with colours").toBeTruthy();
  const fx = run!.colours!.flatMap((c) => c.fx ?? []);
  expect(fx.filter((f) => f.startsWith("::")), "no pseudo-element effect reported").toEqual([]);
  expect(fx).toContain("text-decoration-line line-through");
  expect(textColourMisses("t", fillOf(run!.colours!, "STRIKETHROUGH"), run!.colours)).toEqual([]);
  expect(textColourMisses("t", fillOf(run!.colours!), run!.colours).join()).toMatch(/decoration line-through.*Figma none/);
});

test("decoration capture plant: a ::first-letter that adds its own underline fails", async ({ browser }) => {
  test.skip(!packPresent(), "figma-diff: design pack absent");
  const cap = await captureSpecimen(browser, stamp, "light", (n) => {
    const s = document.createElement("style");
    s.textContent = "[data-deco-plant] *::first-letter, [data-deco-plant]::first-letter { text-decoration-line: underline; }";
    document.head.append(s);
    (n as HTMLElement).setAttribute("data-deco-plant", "");
  });
  const run = cap.runs.find((r) => r.colours?.length);
  expect(run, "a text run with colours").toBeTruthy();
  const fx = run!.colours!.flatMap((c) => c.fx ?? []);
  expect(fx.join("; ")).toMatch(/::first-letter textDecorationLine underline/);
  expect(textColourMisses("t", fillOf(run!.colours!), run!.colours).join()).toMatch(/text effect ::first-letter/);
});

// F5r H1 (checker plant, lead OK 2026-11-08): an ancestor strike is not drawn on text inside an inline-block or an absolutely
// positioned box, so the capture must not report it; against a Figma STRIKETHROUGH fill the run must fail as "decoration none".
// The plant runs in the page (serialised without its closure), so each style is written into its own function.
const wrapPlant = (style: "inline-block" | "absolute") => style === "inline-block"
  ? (n: Element) => {
    (n as HTMLElement).style.setProperty("text-decoration-line", "line-through");
    const w = document.createTreeWalker(n, NodeFilter.SHOW_TEXT); const ts: Text[] = [];
    for (let t = w.nextNode(); t; t = w.nextNode()) if ((t.textContent ?? "").trim()) ts.push(t as Text);
    for (const t of ts) { const s = document.createElement("span"); s.style.display = "inline-block"; t.replaceWith(s); s.append(t); }
  }
  : (n: Element) => {
    (n as HTMLElement).style.setProperty("text-decoration-line", "line-through");
    const w = document.createTreeWalker(n, NodeFilter.SHOW_TEXT); const ts: Text[] = [];
    for (let t = w.nextNode(); t; t = w.nextNode()) if ((t.textContent ?? "").trim()) ts.push(t as Text);
    for (const t of ts) { const s = document.createElement("span"); s.style.position = "absolute"; t.replaceWith(s); s.append(t); }
  };
for (const [name, style] of [["an inline-block", "inline-block"], ["an absolutely positioned span", "absolute"]] as const) {
  test(`decoration capture plant: ${name} inside a struck ancestor fails against a STRIKETHROUGH fill`, async ({ browser }) => {
    test.skip(!packPresent(), "figma-diff: design pack absent");
    const cap = await captureSpecimen(browser, stamp, "light", wrapPlant(style));
    const run = cap.runs.find((r) => r.colours?.length);
    expect(run, "a text run with colours").toBeTruthy();
    expect(run!.colours!.flatMap((c) => c.fx ?? [])).not.toContain("text-decoration-line line-through");
    expect(textColourMisses("t", fillOf(run!.colours!, "STRIKETHROUGH"), run!.colours).join()).toMatch(/decoration none at .*Figma line-through/);
  });
}

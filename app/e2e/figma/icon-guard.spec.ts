// Icon guard plants on real icons (team lead ruling 1, 2026-11-06): each plant changes one real gallery icon specimen in the page,
// captures it exactly as the component gate does (lib/capture.ts) and must fail the guarded verdict against its page-04 PNG.
// Session F1 made it (resume 4). The unplanted icons are the component gate's own cases (components.spec.ts).
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test } from "@playwright/test";
import { componentVerdict, type AaAllowance } from "./lib/checks.ts";
import { captureSpecimen, type Comp } from "./lib/capture.ts";
import { FIGMA_DIR, PACK, packPresent } from "./lib/pack.ts";

const reg = JSON.parse(readFileSync(join(FIGMA_DIR, "components.json"), "utf8")) as { components: Comp[] };
const allow = JSON.parse(readFileSync(join(FIGMA_DIR, "allowances.json"), "utf8")) as { allowances: AaAllowance[] };

type Plant = { name: string; icon: string; theme: "light" | "dark"; plant: (node: Element) => void };
const PLANTS: Plant[] = [
  { name: "removed info dot", icon: "icon-info", theme: "light", plant: (n) => n.querySelectorAll("path")[1].setAttribute("d", "M12 16V12") },
  { name: "stroke 1.5 (Figma 1.75)", icon: "icon-sliders", theme: "dark", plant: (n) => n.querySelectorAll("path").forEach((p) => p.setAttribute("stroke-width", "1.5")) },
  { name: "stroke 1.5 (Figma 1.75)", icon: "icon-chart", theme: "light", plant: (n) => n.querySelectorAll("path").forEach((p) => p.setAttribute("stroke-width", "1.5")) },
  { name: "stroke 1.5 (Figma 1.75)", icon: "icon-chart", theme: "dark", plant: (n) => n.querySelectorAll("path").forEach((p) => p.setAttribute("stroke-width", "1.5")) },
  { name: "wrong colour token (--accent-text)", icon: "icon-menu", theme: "light", plant: (n) => (n as HTMLElement).style.setProperty("color", "var(--accent-text)") },
  { name: "1 px shift", icon: "icon-menu", theme: "light", plant: (n) => (n.querySelector("svg") as SVGElement).style.setProperty("transform", "translateX(1px)") },
  { name: "0.5 px shift", icon: "icon-menu", theme: "light", plant: (n) => (n.querySelector("svg") as SVGElement).style.setProperty("transform", "translate(0.5px, 0.5px)") },
  { name: "0.5 px shift", icon: "icon-search", theme: "dark", plant: (n) => (n.querySelector("svg") as SVGElement).style.setProperty("transform", "translateY(0.5px)") },
  { name: "removed path", icon: "icon-info", theme: "light", plant: (n) => n.querySelectorAll("path")[0].remove() },
  { name: "removed path", icon: "icon-layers", theme: "dark", plant: (n) => n.querySelectorAll("path")[0].remove() },
];

for (const p of PLANTS) {
  test(`icon guard plant: ${p.name} on ${p.icon} ${p.theme} fails`, async ({ browser }) => {
    const c = reg.components.find((x) => x.name === p.icon) as Comp;
    const png = join(PACK, c.png.replace("{theme}", p.theme));
    test.skip(!packPresent() || !existsSync(png), "figma-diff: design pack absent; icon plants skipped");
    const clean = await captureSpecimen(browser, c, p.theme);
    const planted = await captureSpecimen(browser, c, p.theme, p.plant);
    expect(planted.actual.equals(clean.actual), "the plant changed the render").toBe(false);
    const v = componentVerdict(p.icon, readFileSync(png), planted.actual, allow.allowances, [], p.theme);
    expect({ pass: v.pass, pct: v.pct, guard: v.guard }, `${p.icon} ${p.theme}: ${p.name}`).toMatchObject({ pass: false });
  });
}

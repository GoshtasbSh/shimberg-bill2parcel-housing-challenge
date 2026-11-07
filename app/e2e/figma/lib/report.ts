// The FIGMA PIXEL GATE HTML report: a per-frame table (frame, theme, diff %, worst region %, geometry misses, coverage matched/required),
// a mask table, and per frame the Figma PNG, the render and the diff with masked areas drawn hatched. Written to app/e2e/figma/report/ (gitignored).
// Session F1 made it (WP3); run.ts calls writeReport after the Playwright run.
import type { Rect } from "./checks.ts";
import type { Scope } from "./scope.ts";

export type FrameResult = {
  slug: string; theme: string; pass: boolean; diffPct: number | null; worstRegion: { name: string; pct: number } | null;
  coverage: { matched: number; required: number }; geometryMisses: string[]; unmatched: string[]; unknownKeys: string[];
  typeMisses: string[]; colourMisses: string[]; fontErrors: string[]; maskErrors: string[]; sizeError: string | null;
  masks: Array<{ id: string; rect: Rect; area_pct: number }>; frameSize: [number, number];
};

const esc = (s: string) => s.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c] as string);
const pct = (v: number | null | undefined) => (v === null || v === undefined ? "n/a" : `${v.toFixed(2)}%`);

function list(title: string, items: string[]): string {
  return items.length ? `<details><summary>${esc(title)} (${items.length})</summary><ul>${items.slice(0, 300).map((i) => `<li>${esc(i)}</li>`).join("")}</ul></details>` : "";
}

export function writeReport(scope: Scope, results: FrameResult[]): string {
  const rows = results.map((r) => `<tr class="${r.pass ? "ok" : "red"}"><td>${esc(r.slug)}</td><td>${r.theme}</td><td>${pct(r.diffPct)}</td><td>${r.worstRegion ? `${pct(r.worstRegion.pct)} ${esc(r.worstRegion.name)}` : "n/a"}</td><td>${r.geometryMisses.length + r.unmatched.length + r.unknownKeys.length}</td><td>${r.coverage.matched}/${r.coverage.required}</td><td>${r.pass ? "green" : "RED"}</td></tr>`).join("");
  const skipped = scope.entries.filter((e) => e.state !== "check").map((e) => `<li>${esc(e.slug)}: ${esc(e.note)}</li>`).join("");
  const maskRows = results.flatMap((r) => r.masks.map((m) => `<tr><td>${esc(r.slug)}</td><td>${r.theme}</td><td>${esc(m.id)}</td><td>${m.rect.map((v) => v.toFixed(0)).join(", ")}</td><td>${m.area_pct.toFixed(2)}%</td></tr>`)).join("");
  const frames = results.map((r) => {
    const [w, h] = r.frameSize;
    const hatch = r.masks.map((m) => `<div class="mask" style="left:${(100 * m.rect[0]) / w}%;top:${(100 * m.rect[1]) / h}%;width:${(100 * m.rect[2]) / w}%;height:${(100 * m.rect[3]) / h}%" title="${esc(m.id)}"></div>`).join("");
    const img = (kind: string) => `<figure><figcaption>${kind}</figcaption><div class="shot"><img src="results/${esc(r.slug)}-${r.theme}.${kind}.png" alt="${kind} ${esc(r.slug)} ${r.theme}">${hatch}</div></figure>`;
    return `<section><h2>${esc(r.slug)} ${r.theme}: ${r.pass ? "green" : "RED"}</h2>${r.sizeError ? `<p class="err">${esc(r.sizeError)}</p>` : ""}
      <div class="row">${img("expected")}${img("actual")}${img("diff")}</div>
      ${list("fonts", r.fontErrors)}${list("masks", r.maskErrors)}${list("coverage: unmatched nodes", r.unmatched)}${list("unknown data-figma-key", r.unknownKeys)}
      ${list("geometry", r.geometryMisses)}${list("type", r.typeMisses)}${list("colour", r.colourMisses)}</section>`;
  }).join("");
  return `<!doctype html><html lang="en"><head><meta charset="utf-8"><title>figma-diff report</title><style>
body{font:14px/1.4 system-ui,sans-serif;margin:24px;color:#111;background:#fff}table{border-collapse:collapse;margin:12px 0}td,th{border:1px solid #ccc;padding:4px 8px;text-align:left}
tr.red td:last-child{color:#b00020;font-weight:600}tr.ok td:last-child{color:#1b5e20}.row{display:flex;gap:12px;flex-wrap:wrap}figure{margin:0;max-width:32%}
.shot{position:relative}.shot img{width:100%;display:block;border:1px solid #ccc}.mask{position:absolute;background:repeating-linear-gradient(45deg,rgba(255,0,128,.45) 0 4px,transparent 4px 8px);outline:1px solid rgba(255,0,128,.8)}
.err{color:#b00020}</style></head><body><h1>figma-diff: id ${esc(scope.id ?? "(none)")}</h1>
<table><thead><tr><th>frame</th><th>theme</th><th>diff %</th><th>worst region %</th><th>geometry misses</th><th>coverage matched/required</th><th>result</th></tr></thead><tbody>${rows}</tbody></table>
<h2>Skipped</h2><ul>${skipped}</ul><h2>Masks</h2><table><thead><tr><th>frame</th><th>theme</th><th>mask</th><th>rect</th><th>area</th></tr></thead><tbody>${maskRows}</tbody></table>${frames}</body></html>`;
}

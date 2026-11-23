// The judged static site end to end (D-4.12, Session V27 static adapter): `vite build --mode static` serving a real `make publish`
// output (playwright.static.config.ts). Every unit comes from data/ (never /api, never a fixture), the default page opens the latest
// published bill's run, the results, county (with its place table), why and compare pages render the published Figures, the county CSV
// downloads from them, and a run file whose bytes do not match publish.json's sha is refused with no number shown.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { expect, test, type Page } from "@playwright/test";

const dir = process.env.B2P_STATIC_E2E_DIR ?? "";
const index = JSON.parse(readFileSync(join(dir, "site", "publish.json"), "utf8")) as { runs: Array<{ run_id: string; files: Record<string, string> }> };
const bills = JSON.parse(readFileSync(join(dir, "site", "bills.json"), "utf8")) as { bills: Array<{ run_id: string; project_id: string }> };
const RUN = bills.bills[0]?.run_id ?? "";
const run = JSON.parse(readFileSync(join(dir, "site", "runs", RUN, "run.json"), "utf8")) as {
  places: Array<{ fips: string; name: string; kind?: string }>;
  figures: Array<{ level: string; badges?: string[]; labels?: string[]; side?: string | null; source_status?: string | null; cannot_say?: string[];
    stamp_scope?: string; county_fips?: string; p_meaningful?: number | null; se_p_meaningful?: number | null }>;
};
const COUNTY = run.places[0];
const RESULTS = `/fl/published/${RUN.slice(0, 8)}?run_hash=${RUN}`;
const desktop = (name: string) => name.startsWith("static-desktop");
// lead 2026-11-22: a real run whose rules files have no clause ledger publishes no ledger.json (the page says "not computed"); the
// ledger checks run only when publish.json lists it, and the synthetic site (no B2P_STATIC_SITE) must always list it
const SYNTHETIC_SITE = !process.env.B2P_STATIC_SITE;
const HAS_LEDGER = Object.hasOwn(index.runs.find((r) => r.run_id === RUN)?.files ?? {}, "ledger.json");

/** Every request the page makes outside the hashed build assets. */
function track(page: Page): string[] {
  const seen: string[] = [];
  page.on("request", (r) => {
    const p = new URL(r.url()).pathname;
    if (!p.startsWith("/assets/")) seen.push(p);
  });
  return seen;
}

async function settle(page: Page): Promise<void> {
  await page.waitForLoadState("networkidle");
  await expect(page.locator("[aria-busy='true']")).toHaveCount(0);
}

test("the site under test publishes one run with its listed files", () => {
  expect(RUN).toMatch(/^[0-9a-f]{64}$/);
  const entry = index.runs.find((r) => r.run_id === RUN);
  expect(entry && Object.keys(entry.files)).toContain("run.json");
  expect(COUNTY?.fips).toMatch(/^\d{5}$/);
});

// Session V23 (lead decision on the synthetic marker): the synthetic site states data_kind synthetic and every page, home and each run
// page, shows the synthetic-data label first, as a note. A real site (B2P_STATIC_SITE, every run stated real in publish.json and in its
// run.json) shows no label on any page.
const KIND_PAGES = (base: string) => ["/", RESULTS, `${base}/why?run_hash=${RUN}`, `${base}/compare?run_hash=${RUN}`, `${base}/rules?run_hash=${RUN}`, "/how-it-works"];
test("a synthetic run is labelled on every page; a real site carries no label", async ({ page }) => {
  const kinds = index.runs.map((r) => (r as { data_kind?: string }).data_kind);
  const real = !SYNTHETIC_SITE && kinds.every((k) => k === "real") && (run as { run?: { data_kind?: string } }).run?.data_kind === "real";
  if (SYNTHETIC_SITE) expect(kinds).toEqual(["synthetic"]);
  for (const path of KIND_PAGES(`/fl/published/${RUN.slice(0, 8)}`)) {
    await page.goto(path);
    await settle(page);
    const label = page.getByRole("note").filter({ hasText: /^Synthetic data, not real\./ });
    if (real) await expect(label, path).toHaveCount(0);
    else {
      await expect(label, path).toBeVisible();
      await expect(label, path).toHaveCount(1);
    }
  }
});

test("home opens the latest published run from data/, with no fixture banner and no /api request", async ({ page }, info) => {
  const seen = track(page);
  await page.goto("/");
  await settle(page);
  await expect(page.getByRole("heading", { level: 1 })).toHaveCount(1);
  if (desktop(info.project.name)) await expect(page.getByText(RUN.toUpperCase()).or(page.getByText(RUN)).first()).toBeVisible(); // the phone layout does not print it
  await expect(page.getByText(/FIXTURE/)).toHaveCount(0);
  expect(seen.some((p) => p.startsWith("/api"))).toBe(false);
  expect(seen).toContain("/data/publish.json");
  expect(seen).toContain(`/data/runs/${RUN}/run.json`);
});

test("home links carry the published bill's alias and every one opens a real page (lead fix 1 after 7c9c6ea)", async ({ page }) => {
  const alias = bills.bills[0]?.project_id ?? "";
  await page.goto("/");
  await settle(page);
  const hrefs = [...new Set(await page.locator("a[href^='/fl/']").evaluateAll((as) => as.map((a) => a.getAttribute("href") ?? "")))];
  expect(hrefs.length).toBeGreaterThan(0);
  for (const href of hrefs) expect(href.startsWith(`/fl/${alias}/`), href).toBe(true);
  for (const href of hrefs) {
    await page.goto(href);
    await settle(page);
    await expect(page.getByRole("heading", { level: 1 }), href).toHaveCount(1);
    await expect(page.getByText("This run is not in this workspace"), href).toHaveCount(0);
    await expect(page.getByText("No numbers are shown from this run"), href).toHaveCount(0);
  }
});

// Session V23 (lead decision 3): the breadcrumb names the bill by its bills.json title, never by the route alias.
test("results names the bill by its published title, not the route alias", async ({ page }, info) => {
  test.skip(!desktop(info.project.name), "the breadcrumb is on the desktop layout");
  const b = bills.bills[0] as { project_id: string; title?: string };
  await page.goto(`/fl/${b.project_id}/${RUN.slice(0, 8)}?run_hash=${RUN}`);
  await settle(page);
  const crumb = page.getByRole("navigation", { name: /breadcrumb/i });
  if (b.title) await expect(crumb.getByText(b.title, { exact: true })).toBeVisible();
  await expect(crumb.getByText(b.project_id, { exact: true })).toHaveCount(0);
});

test("results: the statewide Figure, its uncapped supply line and builder-response label, from the published run", async ({ page }) => {
  await page.goto(RESULTS);
  await settle(page);
  await expect(page.getByRole("heading", { level: 1 })).toHaveCount(1);
  await expect(page.getByText(/homes permitted/).first()).toBeVisible();
  await expect(page.getByText(/uncapped supply potential \(before the demand ceiling\)/).first()).toBeVisible();
  await expect(page.getByText(/Builder response/).first()).toBeVisible();
  await expect(page.getByText(/FIXTURE/)).toHaveCount(0);
});

test("results: the builder-floor label shows from the Figure's builder_response_at_floor badge (V27 item d)", async ({ page }) => {
  const floored = run.figures.find((f) => f.level === "state" && f.badges?.includes("builder_response_at_floor"));
  const label = floored?.labels?.find((l) => l.startsWith("builder response at floor"));
  expect(label, "the synthetic run is on the floor (make_site.py FLOOR_E0)").toBeTruthy();
  await page.goto(RESULTS);
  await settle(page);
  await expect(page.getByText(label ?? "").first()).toBeVisible();
});

test("county page: the county Figure, its place table and the county CSV from the published Figures", async ({ page }, info) => {
  const seen = track(page);
  await page.goto(`/fl/published/${RUN.slice(0, 8)}?geo=county:${COUNTY.fips}&run_hash=${RUN}`);
  await settle(page);
  await expect(page.getByRole("heading", { level: 1, name: COUNTY.name })).toBeVisible();
  const places = page.getByRole("table").filter({ hasText: "County total" });
  if (index.runs.find((r) => r.run_id === RUN)?.files["places_unit.json"]) {
    await expect(places).toHaveCount(1);
    expect(seen).toContain(`/data/runs/${RUN}/places_unit.json`);
  }
  test.skip(!desktop(info.project.name), "the CSV button check runs once, on desktop");
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: "Download county CSV" }).click();
  const file = await download;
  const text = readFileSync((await file.path()) ?? "", "utf8");
  expect(text).toContain(COUNTY.fips);
  expect(text).toContain(RUN);
});

// V23 (lead pick B 2026-11-23, D-3.9): the county chance line shows the chance's own SE from the published Figure in the lead's format.
test("county page: the chance line carries the Figure's own SE, or SE pending when it has none (V23)", async ({ page }) => {
  const diff = run.figures.find((f) => f.level === "county" && f.stamp_scope === "difference" && f.county_fips === COUNTY.fips);
  test.skip(diff?.p_meaningful == null, "this run's county Figure has no chance above T");
  const se = diff?.se_p_meaningful;
  const want = se == null ? "(SE pending)." : se < 1 / 1024 ? "(< 1 in 1,024)." : Math.round(se * 100) === 0 ? "(± < 0.1 in 10)." : `(± ${(Math.round(se * 100) / 10).toFixed(1)} in 10).`;
  await page.goto(`/fl/published/${RUN.slice(0, 8)}?geo=county:${COUNTY.fips}&run_hash=${RUN}`);
  await settle(page);
  await expect(page.getByText(/^Chance it adds more than about/).first()).toContainText(want);
});

test("why and compare pages read the same published run (drill)", async ({ page }) => {
  await page.goto(`/fl/published/${RUN.slice(0, 8)}/why?run_hash=${RUN}`);
  await settle(page);
  await expect(page.getByRole("heading", { level: 1 })).toHaveCount(1);
  await expect(page.getByText(/What this model cannot tell you/)).toBeVisible();
  await page.goto(`/fl/published/${RUN.slice(0, 8)}/compare?run_hash=${RUN}`);
  await settle(page);
  await expect(page.getByRole("heading", { level: 1 })).toHaveCount(1);
});

test("compare: the ranking across builder response from the published beta_sweep.json, and the comparison CSV and PDF (V27 items a, b)", async ({ page }, info) => {
  const seen = track(page);
  await page.goto(`/fl/published/${RUN.slice(0, 8)}/compare?run_hash=${RUN}`);
  await settle(page);
  const listed = index.runs.find((r) => r.run_id === RUN)?.files["beta_sweep.json"];
  if (listed) {
    await expect(page.getByRole("table", { name: /Ranking across builder response/ })).toBeVisible();
    expect(seen).toContain(`/data/runs/${RUN}/beta_sweep.json`);
  } else await expect(page.getByText(/Ranking across builder response: not computed/)).toBeVisible();
  test.skip(!desktop(info.project.name), "the download checks run once, on desktop");
  for (const [label, head] of [["Download the comparison (CSV)", `# run_hash,${RUN}`], ["Download the comparison (PDF)", "%PDF-1.4"]] as const) {
    const download = page.waitForEvent("download");
    await page.getByRole("button", { name: label }).click();
    const text = readFileSync((await (await download).path()) ?? "", "latin1");
    expect(text.startsWith(head)).toBe(true);
    expect(text).toContain(RUN);
    if (label.endsWith("(PDF)")) {
      // V23: the header names the run's place scope (content/scope.ts), "statewide" only for all 67 counties.
      const counties = run.places.filter((p) => p.kind === "county");
      const scope = counties.length >= 67 ? "statewide" : counties.length === 1 ? counties[0].name : `${counties.length} counties`;
      expect(text).toContain(`over five years, ${scope}`);
    }
  }
});

// V23 (lead GO 2026-11-23, D-3.8): the Note page's tagged PDF and its CSV, from the published state Figure, on the synthetic and the real site.
test("note: the tagged Housing Impact Note PDF and the Note CSV carry the Figure's cannot-say lines and the run_hash (V23)", async ({ page }, info) => {
  test.skip(!desktop(info.project.name), "the download checks run once, on desktop");
  const state = run.figures.find((f) => f.level === "state" && f.side === null && f.source_status !== "benchmark");
  expect(state?.cannot_say?.length).toBeGreaterThan(0);
  await page.goto(`/fl/published/${RUN.slice(0, 8)}/note?run_hash=${RUN}`);
  await settle(page);
  await expect(page.getByRole("heading", { level: 1, name: /Housing Impact Note/ })).toBeVisible();
  const get = async (label: string): Promise<string> => {
    const download = page.waitForEvent("download");
    await page.getByRole("button", { name: label }).click();
    return readFileSync((await (await download).path()) ?? "", "latin1");
  };
  const pdf = await get("Download the note (PDF)");
  expect(pdf.startsWith("%PDF-1.4")).toBe(true);
  for (const s of ["/StructTreeRoot", "/MarkInfo << /Marked true >>", "/Lang (en-US)", "/S /H1", "/S /H2", "/S /LBody", "(4. What this analysis cannot tell you) Tj", RUN]) expect(pdf).toContain(s);
  const csv = await get("Download the note (CSV)");
  expect(csv.startsWith(`# run_hash,${RUN}`)).toBe(true);
  expect(csv).toContain("coverage_tier,pooled_gate_passed");
  const rows = csv.split("\r\n");
  const at = rows.indexOf("what_this_cannot_tell_you");
  expect(at).toBeGreaterThan(0);
  expect(rows.slice(at + 1).filter(Boolean)).toHaveLength(state?.cannot_say?.length ?? -1);
});

test("rules and why: the bill's rules and the clause ledger from the published rules.json and ledger.json (V27 item c)", async ({ page }) => {
  const files = index.runs.find((r) => r.run_id === RUN)?.files ?? {};
  expect(Object.keys(files)).toContain("rules.json");
  if (SYNTHETIC_SITE) expect(HAS_LEDGER).toBe(true); // never skipped where a ledger exists
  const rules = JSON.parse(readFileSync(join(dir, "site", "runs", RUN, "rules.json"), "utf8")) as { rules: Array<{ evidence_quote?: string }> };
  const seen = track(page);
  await page.goto(`/fl/published/${RUN.slice(0, 8)}/rules?run_hash=${RUN}`);
  await settle(page);
  const quote = rules.rules.find((r) => r.evidence_quote?.trim())?.evidence_quote ?? "";
  await expect(page.getByText(quote, { exact: false }).first()).toBeVisible();
  expect(seen).toContain(`/data/runs/${RUN}/rules.json`);
  await page.goto(`/fl/published/${RUN.slice(0, 8)}/why?run_hash=${RUN}`);
  await settle(page);
  if (!HAS_LEDGER) {
    await expect(page.getByText(/Clause ledger: not computed/).first()).toBeVisible();
    expect(seen).not.toContain(`/data/runs/${RUN}/ledger.json`);
    return;
  }
  const ledger = JSON.parse(readFileSync(join(dir, "site", "runs", RUN, "ledger.json"), "utf8")) as { entries: Array<{ clause_id: string; status: string }> };
  const modelled = ledger.entries.filter((e) => e.status.startsWith("modelled by")).length;
  await expect(page.getByText(`${modelled} of ${ledger.entries.length}`).first()).toBeVisible();
  await expect(page.getByText(ledger.entries[0].clause_id, { exact: true }).first()).toBeVisible();
  expect(seen).toContain(`/data/runs/${RUN}/ledger.json`);
});

test("a run not in publish.json shows the unknown-run page and fetches nothing under runs/", async ({ page }) => {
  const seen = track(page);
  await page.goto(`/fl/published/x?run_hash=${"b".repeat(64)}`);
  await settle(page);
  await expect(page.getByText("This run is not in this workspace")).toBeVisible();
  expect(seen.some((p) => p.startsWith("/data/runs/"))).toBe(false);
});

test("a run.json whose bytes differ from publish.json's sha is refused, and no number is shown", async ({ page }) => {
  await page.route("**/data/runs/*/run.json", async (route) => {
    const res = await route.fetch();
    const body = JSON.parse(await res.text()) as { fit_notes: string[] };
    body.fit_notes.push("changed after publish"); // still valid JSON with a valid Figure set: only the sha check can refuse it
    await route.fulfill({ response: res, body: JSON.stringify(body) });
  });
  await page.goto(RESULTS);
  await settle(page);
  await expect(page.getByText("No numbers are shown from this run")).toBeVisible();
  await expect(page.getByText(/homes permitted/)).toHaveCount(0);
});

test("a published beta_sweep.json or ledger.json whose bytes differ from its sha says the file failed its check (lead fix 2)", async ({ page }) => {
  for (const name of ["beta_sweep.json", "ledger.json"]) {
    await page.route(`**/data/runs/*/${name}`, async (route) => {
      const res = await route.fetch();
      await route.fulfill({ response: res, body: `${await res.text()} ` }); // one byte more: still JSON, only the sha check refuses it
    });
  }
  await page.goto(`/fl/published/${RUN.slice(0, 8)}/compare?run_hash=${RUN}`);
  await settle(page);
  await expect(page.getByText("Ranking across builder response: the published beta sweep failed its check, so no ranking is shown.")).toBeVisible();
  if (SYNTHETIC_SITE) expect(HAS_LEDGER).toBe(true); // never skipped where a ledger exists
  if (!HAS_LEDGER) return; // a run with no ledger.json has no ledger bytes to tamper with
  await page.goto(`/fl/published/${RUN.slice(0, 8)}/why?run_hash=${RUN}`);
  await settle(page);
  await expect(page.getByText("Clause ledger: the published file failed its check, so no rows are shown")).toBeVisible();
  await expect(page.getByText(/Clause ledger: not computed/)).toHaveCount(0);
});

// Session V23 (real-site page walk, 2026-11-22): no published page scrolls sideways at 1440 or 390. A real run showed the home seal's
// 64-hex run id and a long rule field name in the note's limits list running past the viewport.
test("no published page scrolls sideways", async ({ page }) => {
  const base = `/fl/published/${RUN.slice(0, 8)}`;
  const paths = [...KIND_PAGES(base), `${base}/note?run_hash=${RUN}`, `${base}/reproduce?run_hash=${RUN}`, `${RESULTS}&view=map`];
  for (const path of paths) {
    await page.goto(path);
    await settle(page);
    const [sw, w] = await page.evaluate(() => [document.documentElement.scrollWidth, window.innerWidth]);
    expect(sw, `${path} is ${sw} px wide in a ${w} px window`).toBeLessThanOrEqual(w);
  }
});

test("no write route: the static build has no workbench page and makes no request outside data/", async ({ page }) => {
  const seen = track(page);
  await page.goto(`/workbench?run_hash=${RUN}`);
  await settle(page);
  await expect(page.getByText(/Create project|Upload a bill|Compile/i)).toHaveCount(0);
  expect(seen.filter((p) => !p.startsWith("/data/") && p !== "/workbench")).toEqual([]);
});

// Workbench design fixture responses: for each F5 frame, the API response bodies the page asks for, keyed "METHOD /path-template status",
// built only from that frame's own strings (titles, counts, statuses, reasons) and written into app/src/fixtures/design-v2/workbench/<slug>.json.
// Session F5 made it (WP1; WP2 added W3, W3c, W3d, W3e and the M8 write; WP3 added W5, W6 and W6-rerunning, the last only as the
// pending-state source); scripts/fixtures-design.mjs calls writeWorkbenchFixtures once. Output is gitignored and loads in the Vite mode figma only.
// Session V28b added W8 (GET /llm/providers from the frame's picker rows, never a key) and W7 (the parcel search hit and card from
// the frame's strings, plus the map's decorative parcel rectangles: their boxes from nodes/light/w7.json and their fill class read from
// the light frame PNG at an inset corner, design-only and figma mode only).
import { createHash } from "node:crypto";
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { PNG } from "pngjs";

/** The project id every workbench frame route uses (pack.ts placeholders(): ":id" is "design"). */
export const DESIGN_PROJECT = "design";
const P = "/api/projects/{project_id}";
// The design fixture's fixed clock and time zone: the frame's own clock times read as UTC on one day (no real date is claimed).
const DAY = "2026-11-02";
const YEAR = "2026";
const MONTHS = { Jan: "01", Feb: "02", Mar: "03", Apr: "04", May: "05", Jun: "06", Jul: "07", Aug: "08", Sep: "09", Oct: "10", Nov: "11", Dec: "12" };
const HASH = "0".repeat(64);

class Missing extends Error {}

// Session V27 (F6): the W6 levers. The pack folder (for the bar heights in nodes/) is set by writeWorkbenchFixtures; the run_hash is the
// pack.ts placeholder (sha256 of a label, no real run); each point is a copy of the synthetic fixture's state difference Figure with the
// frame's bar height as its median (fixture values, never real) and the no-feedback line the engine writes (vocab terms.no_feedback).
let PACK_DIR = "";
const APP_DIR = join(dirname(fileURLToPath(import.meta.url)), "..");
const DESIGN_RUN_HASH = createHash("sha256").update("bill2parcel design fixture (not a run)").digest("hex");
const HOLDS = /no_feedback: \{ label: "([^"]+)"/.exec(readFileSync(join(APP_DIR, "src/api/vocab.ts"), "utf8"))?.[1] ?? "";
const SYN = join(APP_DIR, "src/fixtures/synthetic/public/run.cafecafecafecafecafecafecafecafecafecafecafecafecafecafecafecafe.json");
const LEVERS_ROOT = "Main[0]/Content[0]/Frame[0]/Frame[0]";
const esc = (x) => x.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** The frame's levers (label, levels, unit from the chip, default) and the saved point of each level, keyed by its exact path. */
function leverFixtures(r, slug, run, scenario) {
  const nodes = JSON.parse(readFileSync(join(PACK_DIR, "nodes", "light", `${slug}.json`), "utf8")).nodes;
  const height = (key) => nodes.find((n) => n.key === `${slug}/${key}`)?.box?.[3] ?? null;
  const labels = r.all(new RegExp(`^${esc(LEVERS_ROOT)}/Lever: [^/]+\\[0\\]/Frame\\[0\\]/[^/]+\\[0\\]$`)).filter((t) => !/^[\d.]+ ?[%×]$/.test(t));
  const syn = JSON.parse(readFileSync(SYN, "utf8")).answers;
  const fig0 = syn.figures.find((f) => f.level === "state" && f.stamp_scope === "difference");
  const levers = [];
  const out = {};
  for (const label of labels) {
    const K = `${LEVERS_ROOT}/Lever: ${label}[0]`;
    const levelTexts = [];
    for (let i = 0; ; i++) {
      const t = r.all(new RegExp(`^${esc(K)}/Frame\\[1\\]/Frame\\[${i}\\]/[^/]+\\[0\\]$`))[0];
      if (t === undefined) break;
      levelTexts.push(t);
    }
    const chip = r.byKey(new RegExp(`^${esc(K)}/Frame\\[0\\]/Frame\\[1\\]/[^/]+\\[0\\]$`));
    const levels = levelTexts.map(Number);
    const unit = /%$/.test(chip) ? "%" : "x";
    const bill = /(\d+(?:\.\d+)?)% is the bill as written/.exec(r.all(new RegExp(`^${esc(K)}/[^/]+\\[0\\]$`))[0] ?? "");
    const def = bill ? Number(bill[1]) : Number(chip.replace(/[^\d.]/g, ""));
    const id = label.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, "");
    levers.push({ id, label, unit, levels, default: def, source: "design fixture" });
    levels.forEach((level, i) => {
      const h = height(`${K}/Frame[1]/Frame[${i}]/Rectangle[0]`);
      if (h === null) throw new Missing(`${slug}: no bar ${i} of ${label}`);
      const median = Math.round(h * 100); // the drawn bar height as the fixture median (never a real number)
      const fig = { ...fig0, scenario, run_hash: DESIGN_RUN_HASH, median, p10: median, p90: median, cannot_say: [...fig0.cannot_say, HOLDS] };
      out[`GET /api/projects/${DESIGN_PROJECT}/runs/${run}/points/${id}/${level} 200`] = {
        schema: "b2p.lever_point/4", run_hash: DESIGN_RUN_HASH, lever: id, level, lock_sha: null, levers_sha: HASH, synthetic: true,
        answers: { ...syn, run_hash: DESIGN_RUN_HASH, figures: [fig] },
      };
    });
  }
  out[`GET ${P}/runs/{run_id}/levers 200`] = levers;
  return out;
}

/** Text lookup over one frame's visible strings: by a regex on the key (after the slug) or on the characters. */
function reader(frame, texts) {
  const vis = texts.filter((t) => t.visible !== false && typeof t.characters === "string");
  const rest = (t) => t.key.slice(frame.length + 1);
  const byKey = (re) => {
    const t = vis.find((x) => re.test(rest(x)));
    if (!t) throw new Missing(`${frame}: no text with key ${re}`);
    return t.characters;
  };
  const byText = (re) => {
    const t = vis.find((x) => re.test(x.characters));
    if (!t) throw new Missing(`${frame}: no text matching ${re}`);
    return t.characters;
  };
  const all = (re) => vis.filter((x) => re.test(rest(x))).map((x) => x.characters);
  return { byKey, byText, all };
}

const num = (s, re) => {
  const m = re.exec(s);
  if (!m) throw new Missing(`no number ${re} in "${s}"`);
  return Number(m[1]);
};
const at = (hms) => `${DAY}T${hms.length === 5 ? `${hms}:00` : hms}Z`;
const minus = (iso, s) => new Date(Date.parse(iso) - s * 1000).toISOString().replace(".000Z", "Z");
/** "2 min 40 s" or "11 s" -> seconds. */
const secs = (s) => {
  const m = /(?:(\d+) min)?\s*(?:(\d+) s)?/.exec(s.trim());
  return Number(m?.[1] ?? 0) * 60 + Number(m?.[2] ?? 0);
};
const dayMonth = (s) => {
  const m = /\b(\d{1,2}) (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\b/.exec(s);
  if (!m) throw new Missing(`no date in "${s}"`);
  return `${YEAR}-${MONTHS[m[2]]}-${m[1].padStart(2, "0")}T09:00:00Z`;
};

/** Project title parts: the bill number is the text before " · " ("HB 1389 · Live Local 2026" -> "HB 1389"). */
function project(title, extra = {}) {
  return {
    id: DESIGN_PROJECT,
    title,
    created_at: `${YEAR}-10-12T09:00:00Z`,
    label: "design fixture",
    archived_run_ids: [],
    bill: null,
    draft: null,
    published_run_id: null,
    rules_versions: [],
    settings: { summary_enabled: true },
    ...extra,
  };
}
function bill(billNumber, status, uploadedAt) {
  return {
    stored_name: "bill.txt",
    original_name: "pasted text",
    kind: "text",
    url: null,
    bytes: 1,
    sha256: HASH,
    uploaded_at: uploadedAt,
    metadata: { bill_number: billNumber, status, amended_sections: [], created_sections: [] },
    warnings: [],
  };
}
/** One ready layer: the W2 and W2b sidebars draw the Data and methods check and no layer count. */
const READY_LAYER = { id: "design-layer-0", name: "design fixture", status: "ready", coverage: null, snapshot: null, has_data: true, steps: [], problem: null, known_limits: [] };
const draftInfo = (compiledAt) => ({ rules_id: DESIGN_PROJECT, file: "drafts/design.yaml", hash: HASH, compiled_at: compiledAt, log_file: "drafts/design.log.json" });
const rulesVersion = (version, committedAt) => ({ version, hash: HASH, file: `rules/${version}.yaml`, note: "design fixture", committed_at: committedAt, reviewer: null });
function rule(id, extra) {
  return { id, kind: "parameter", field: "design_fixture", value: null, unit: "none", citation: { clause: "0" }, confidence: 0.5, status: "approved", ...extra };
}
function draftView(version, rules, counts, problems = []) {
  return {
    rules_file: {
      id: DESIGN_PROJECT,
      title: "design fixture",
      version,
      changelog: [],
      source: { kind: "bill", status: "enrolled" },
      scope: { applies_to: "state", jurisdictions: ["FL"] },
      scenario_type: "bill",
      rules,
    },
    hash: HASH,
    runnable: problems.length === 0,
    problems,
    not_consumed: [],
    counts: { pending: 0, approved: 0, edited: 0, rejected: 0, ...counts },
  };
}
const providerOf = (label) => (/NaviGator/.test(label) ? "navigator" : "fake");
function compileLog(providerLabel, model, steps) {
  return { provider: providerOf(providerLabel), model, status: "ok", steps: steps.map(([step, count]) => ({ step, count, detail: "", seconds: 0 })) };
}
function job(state, steps, startedAt, extra = {}) {
  return { id: "design-compile", kind: "compile", project_id: DESIGN_PROJECT, state, submitted_at: startedAt, started_at: startedAt, steps, ...extra };
}

/** The sidebar counts every workbench frame draws: "<n> left" (pending rules) and "<n> runs". */
function sidebar(r) {
  const left = num(r.byKey(/nav Review rules\[0\]\/Frame\[1\]\//), /(\d+) left/);
  const runs = num(r.byKey(/nav Results\[0\]\/Frame\[1\]\//), /(\d+) runs/);
  return { left, runs };
}
function runRows(n, rows = []) {
  const out = rows.slice(0, n);
  for (let i = out.length; i < n; i++) out.push({ run_id: `design-${i}`, status: "archived", footer: "" });
  return out.map((x, i) => ({ run_id: x.run_id, started_at: minus(`${DAY}T12:00:00Z`, i * 86400), duration_s: 1, scenarios: [], counties: [], status: x.status, stale: false, stale_reasons: [], footer: x.footer }));
}

/** The compile steps W2 and W2b draw: label row -> step name, detail, elapsed, state. */
function compileSteps(r, failed) {
  const rows = [0, 1, 2, 3, 4].map((i) => r.all(new RegExp(`^Main\\[0\\]/Content\\[0\\]/Frame\\[0\\]/Frame\\[2\\]/Frame\\[${i}\\]/(Frame\\[0\\]/[^/]+|[^/]+)\\[0\\]$`)));
  const names = ["split", "resolve_statute", "extract", "attach_quotes", "flag"];
  return rows.map((texts, i) => {
    const detail = texts[1] ?? "";
    const time = texts.find((t) => /^\d+( min)?( \d+)? s$|^\d+ min \d+ s$/.test(t)) ?? "";
    const count = /(\d+)/.exec(detail);
    const state = i < 2 ? "done" : i === 2 ? (failed ? "failed" : "running") : "running";
    return { name: names[i], count: count ? Number(count[1]) : null, detail, elapsed_s: secs(time), state };
  });
}

function drafted(r) {
  const ids = r.all(/^Main\[0\]\/Content\[0\]\/Frame\[1\]\/Frame\[0\]\/Frame\[\d+\]\/R-\d+\[0\]$/);
  const labels = r.all(/^Main\[0\]\/Content\[0\]\/Frame\[1\]\/Frame\[0\]\/Frame\[\d+\]\/(?!R-\d+\[0\])[^/]+\[0\]$/);
  return ids.map((id, i) => rule(id, { note: labels[i], evidence_quote: i === ids.length - 1 ? null : "design fixture", status: "pending" }));
}

const RATING = { low: 0.3, medium: 0.6, high: 0.9 };
const STATUS_OF = (pill) => (/edited/i.test(pill) ? "edited" : /^Approved/.test(pill) ? "approved" : /^Rejected/.test(pill) ? "rejected" : "pending");

/**
 * W3, W3c, W3d, W3e (Session F5 WP2): the project, draft (the focused rule and the queue rows the frame draws, counts from the review
 * bar and the Edited chip), committed versions (the one before the drawn "Commit rules v<x>"), runs, jobs and one ready layer.
 * write: "commit" adds POST /rules/commit 201, "patch" adds PATCH /draft/rules/{rule_id} 200; W3 itself answers a PATCH with its own draft.
 */
function reviewFrame(r, write = "patch") {
  const C = "Main\\[0\\]/Content\\[0\\]";
  const FR = `${C}/Frame\\[0\\]/Rule queue\\[0\\]/Focused rule\\[0\\]`;
  const title = r.byKey(/Workbench sidebar\[0\]\/Frame\[1\]\/Frame\[0\]\/(?!Project\[0\])[^/]+\[0\]$/);
  const billNo = title.split(" · ")[0];
  const runs = num(r.byKey(/nav Results\[0\]\/Frame\[1\]\//), /(\d+) runs/);
  const bar = r.byKey(new RegExp(`^${C}/Review bar\\[0\\]/Frame\\[0\\]/[^/]+\\[0\\]$`));
  const [decided, total] = [num(bar, /^(\d+) of/), num(bar, /of (\d+) decided/)];
  const edited = num(r.byText(/^Edited \d+$/), /(\d+)/);
  const next = /v(\d+)\.(\d+)\.(\d+)/.exec(r.byKey(new RegExp(`^${C}/Review bar\\[0\\]/Frame\\[4\\]/Button\\[0\\]/Label\\[0\\]$`)));
  const nextVersion = `${next[1]}.${next[2]}.${next[3]}`;
  const committed = Number(next[2]) > 0 ? [rulesVersion(`${next[1]}.${Number(next[2]) - 1}.0`, `${YEAR}-10-13T11:00:00Z`)] : [];
  const clause = r.byKey(new RegExp(`^${C}/Frame\\[0\\]/Clause text\\[0\\]/[^/]+\\[0\\]$`)).replace(/^§\s*/, "").split(" · ")[0];
  const id = r.byKey(new RegExp(`^${FR}/Frame\\[0\\]/Frame\\[0\\]/[^/]+\\[0\\]$`));
  const field = r.byKey(new RegExp(`^${FR}/Frame\\[0\\]/(?!Frame)[^/]+\\[0\\]$`));
  const pill = r.byKey(new RegExp(`^${FR}/Frame\\[0\\]/Frame\\[2\\]/[^/]+\\[0\\]$`));
  const note = r.byKey(new RegExp(`^${FR}/(?!Frame)[^/]+\\[0\\]$`));
  const value = r.all(new RegExp(`^${FR}/Frame\\[1\\]/Frame\\[0\\]/.+\\[0\\]$`))[1]; // the value text holds a "/" ("du/acre")
  const [lineStart, lineEnd] = (/lines (\d+) to (\d+)/.exec(r.byKey(new RegExp(`^${FR}/Frame\\[2\\]/[^/]+\\[0\\]$`))) ?? []).slice(1).map(Number);
  const rating = /rating: (\w+)/.exec(r.byKey(new RegExp(`^${FR}/Frame\\[3\\]/[^/]+\\[0\\]$`)))[1];
  // The quote: the clause lines the focused rule cites, joined (frame text).
  const lines = [];
  for (let i = 0; i < 40; i++) {
    const t = r.all(new RegExp(`^${C}/Frame\\[0\\]/Clause text\\[0\\]/Frame\\[0\\]/Frame\\[${i}\\]/[^/]+\\[0\\]$`));
    if (!t.length) break;
    if (Number(t[0]) >= lineStart && Number(t[0]) <= lineEnd) lines.push(t[1]);
  }
  const signed = (status) => (status === "pending" ? {} : { reviewer: "design fixture", reviewed_at: `${YEAR}-10-13T10:00:00Z` });
  const fstatus = STATUS_OF(pill);
  const rules = [
    rule(id, { field, note, value, unit: "none", evidence_quote: lines.join(" ") || "design fixture", confidence: RATING[rating], status: fstatus, citation: { clause, line_start: lineStart, line_end: lineEnd }, ...signed(fstatus) }),
  ];
  for (let i = 0; i < 40; i++) {
    const row = r.all(new RegExp(`^${C}/Frame\\[0\\]/Rule queue\\[0\\]/Frame\\[${i}\\]/[^/]+\\[0\\]$`));
    if (row.length < 2 || !/^R-\d+$/.test(row[0])) break;
    const chips = [1, 2, 3].flatMap((j) => r.all(new RegExp(`^${C}/Frame\\[0\\]/Rule queue\\[0\\]/Frame\\[${i}\\]/Frame\\[${j}\\]/[^/]+\\[0\\]$`)));
    const status = STATUS_OF(chips[chips.length - 1] ?? "");
    const missing = chips.some((c) => /NOT FOUND/.test(c));
    rules.push(rule(row[0], { field: "design_fixture", note: row[1], evidence_quote: missing ? null : "design fixture", confidence: 0.4, status, citation: { clause }, ...signed(status) }));
  }
  const rejected = rules.filter((x) => x.status === "rejected").length;
  const view = draftView(nextVersion, rules, { pending: total - decided, edited, rejected, approved: decided - edited - rejected });
  const proj = project(title, { bill: bill(billNo, "enrolled", `${YEAR}-10-12T09:00:00Z`), draft: draftInfo(`${YEAR}-10-12T10:00:00Z`), rules_versions: committed });
  const out = {
    [`GET ${P} 200`]: proj,
    [`GET ${P}/draft 200`]: view,
    [`GET ${P}/rules 200`]: committed,
    [`GET ${P}/runs 200`]: runRows(runs),
    "GET /api/jobs 200": [],
    "GET /api/layers 200": [READY_LAYER],
  };
  if (write === "commit") out[`POST ${P}/rules/commit 201`] = rulesVersion(nextVersion, `${YEAR}-10-14T11:00:00Z`);
  else out[`PATCH ${P}/draft/rules/{rule_id} 200`] = view;
  return out;
}

/**
 * W5, W6 and W6-rerunning (Session F5 WP3): the project behind the sidebar ("<n> left", "<n> runs", the Bill, Draft and Data checks), the
 * committed version and the one in review from the Rules row, the layer count, the runs (the latest is the drawn parent run), the
 * parent's input check, and for W6 the run itself: its id from the top bar and median, p10 and p90 from the drawn headline.
 */
function runFrame(r, kind) {
  const title = r.byKey(/Workbench sidebar\[0\]\/Frame\[1\]\/Frame\[0\]\/(?!Project\[0\])[^/]+\[0\]$/);
  const billNo = title.split(" · ")[0];
  const { left, runs } = sidebar(r);
  const out = {};
  let parent;
  let committed = "1.0.0";
  let inReview = "1.1.0";
  let layerCount = 1;
  if (kind === "w5") {
    const rows = [0, 1, 6].map((i) => r.all(new RegExp(`^Main\\[0\\]/Content\\[0\\]/Frame\\[0\\]/Frame\\[0\\]/Frame\\[${i}\\]/[^/]+\\[0\\]$`))[1]);
    const v = /v(\d+\.\d+\.\d+) committed \(v(\d+\.\d+\.\d+) in review\)/.exec(rows[0] ?? "");
    if (!v) throw new Missing(`w5: no committed version in "${rows[0]}"`);
    [committed, inReview] = [v[1], v[2]];
    layerCount = num(rows[1] ?? "", /^(\d+) layers/);
    const p = /^run (\S+) \((\w+)\)$/.exec(rows[2] ?? "");
    if (!p) throw new Missing(`w5: no parent run in "${rows[2]}"`);
    parent = { run_id: p[1], status: p[2] === "published" ? "published" : p[2] === "archived" ? "archived" : "unpublished", footer: "" };
  } else {
    const top = r.byKey(/^Main\[0\]\/Workbench top bar\[0\]\/Results · run [^/]+\[0\]$/);
    parent = { run_id: /run (\S+)$/.exec(top)[1], status: "published", footer: "" };
    const head = r.byText(/more homes; in 8 of 10 futures between /);
    const n = (re) => Number(re.exec(head)[1].replace(/,/g, ""));
    const [median, p10, p90] = [n(/About ([\d,]+) more/), n(/between ([\d,]+) and/), n(/and ([\d,]+)\.$/)];
    const scenario = "design-fixture";
    out[`GET ${P}/runs/{run_id} 200`] = {
      label: "design fixture",
      manifest: {
        run_id: parent.run_id, run_hash: DESIGN_RUN_HASH, engine_version: "design fixture", git_commit: null, rules: [{ id: "design-fixture", version: committed, hash: HASH }], assumptions: { id: "design-fixture", version: "1.0.0", hash: HASH },
        layer_snapshots: [], data_snapshot_date: DAY, scenarios: [scenario], geography: "county_fips", horizon_years: 5, draws: 1, seed: 0, outcome_metric: "permits_authorized",
        started_at: `${DAY}T12:00:00Z`, duration_s: 1, status: "published", counties: [], outputs: {}, inputs: [],
      },
      status: "published",
      stale: false,
      stale_reasons: [],
      beta_sweep_status: "not_applicable",
      state: [{ scenario, median, p10, p90, funnel: [], buildout: [], tornado: [], top_driver: null, pooled_gate_passed: false, excluded_counties: [], excluded_parcel_share: null }],
    };
    out[`GET ${P}/runs/{run_id}/counties 200`] = [];
    out[`GET ${P}/runs/{run_id}/funnel 200`] = [];
    Object.assign(out, leverFixtures(r, kind, parent.run_id, scenario));
  }
  const proj = project(title, { bill: bill(billNo, "enrolled", `${YEAR}-10-12T09:00:00Z`), draft: draftInfo(`${YEAR}-10-12T10:00:00Z`), rules_versions: [rulesVersion(committed, `${YEAR}-10-13T11:00:00Z`)] });
  const pendingIds = Array.from({ length: left }, (_, i) => `R-${String(i + 1).padStart(2, "0")}`);
  const rows = runRows(runs, []).map((x, i) => (i === 0 ? { ...x, run_id: parent.run_id, status: parent.status } : x)).reverse();
  // A run job is running only in the re-running state (its tray reads "1 job running").
  const jobs = kind === "w6-rerunning" ? [{ ...job("running", [], `${DAY}T11:58:00Z`), id: "design-run", kind: "run" }] : [];
  return {
    ...out,
    [`GET ${P} 200`]: proj,
    [`GET ${P}/draft 200`]: draftView(inReview, pendingIds.map((id) => rule(id, { status: "pending" })), { pending: left }),
    [`GET ${P}/rules 200`]: proj.rules_versions,
    [`GET ${P}/runs 200`]: rows,
    "GET /api/jobs 200": jobs,
    "GET /api/layers 200": Array.from({ length: layerCount }, (_, i) => ({ ...READY_LAYER, id: `design-layer-${i}` })),
    "GET /api/layers/removed 200": [],
    [`GET ${P}/compile/log 200`]: compileLog("fake", "design fixture", []),
    [`GET ${P}/runs/{run_id}/check 200`]: { stale: false, reasons: [] },
  };
}

/** The project shell every V28b frame draws (V28b): project, draft, rules, runs, jobs, layers and compile log from the sidebar. */
function shellResponses(r, providerLabel = "fake", model = "design fixture") {
  const title = r.byKey(/Workbench sidebar\[0\]\/Frame\[1\]\/Frame\[0\]\/(?!Project\[0\])[^/]+\[0\]$/);
  const billNo = title.split(" · ")[0];
  const { left, runs } = sidebar(r);
  const proj = project(title, { bill: bill(billNo, "enrolled", `${YEAR}-10-12T09:00:00Z`), draft: draftInfo(`${YEAR}-10-12T10:00:00Z`), rules_versions: [rulesVersion("1.0.0", `${YEAR}-10-13T11:00:00Z`)] });
  const pendingIds = Array.from({ length: left }, (_, i) => `R-${String(i + 1).padStart(2, "0")}`);
  return {
    [`GET ${P} 200`]: proj,
    [`GET ${P}/draft 200`]: draftView("1.1.0", pendingIds.map((id) => rule(id, { status: "pending" })), { pending: left }),
    [`GET ${P}/rules 200`]: proj.rules_versions,
    [`GET ${P}/runs 200`]: runRows(runs, []).reverse(),
    "GET /api/jobs 200": [],
    "GET /api/layers 200": [READY_LAYER],
    [`GET ${P}/compile/log 200`]: compileLog(providerLabel, model, []),
  };
}

/** W8 Settings (V28b WP1): the project shell responses plus GET /llm/providers built from the picker rows the frame draws. */
function settingsFrame(r) {
  const row = (i) => r.all(new RegExp(`^Main\\[0\\]/Content\\[0\\]/Frame\\[0\\]/Frame\\[0\\]/Frame\\[${i}\\]/Frame\\[0\\]/[^/]+\\[0\\]$`));
  const [navLabel, navSub] = row(0);
  const [navHost, navModel] = navSub.split(" · ");
  const [claudeLabel, claudeSub] = row(1);
  const claudeHost = claudeSub.split(" · ")[0];
  const score = r.byText(/precision [\d.]+, recall [\d.]+ \(n = \d+\)/);
  const hosts = [
    { id: "navigator", label: navLabel, host: navHost, base_url: `https://${navHost}/v1`, adapter: "openai_chat" },
    { id: "anthropic", label: claudeLabel, host: claudeHost, base_url: `https://${claudeHost}/v1`, adapter: "anthropic_messages" },
  ];
  return {
    "GET /api/llm/providers 200": {
      hosts,
      local_mode: true,
      default: { kind: "navigator", host: navHost, model: navModel, server_key: true },
      scores: [{ host: navHost, model: navModel, precision: num(score, /precision ([\d.]+)/), recall: num(score, /recall ([\d.]+)/), matched: 0, gold: num(score, /n = (\d+)/), inputs: 1 }],
    },
    ...shellResponses(r, navLabel, navModel),
  };
}

/** W7 (V28b WP3): the project shell responses, one search hit and the parcel card from the frame's strings. */
function parcelFrame(r) {
  const out = shellResponses(r);
  const title = r.byKey(/^Main\[0\]\/Content\[0\]\/Parcel drawer\[0\]\/Frame\[0\]\/Parcel [^/]+\[0\]$/);
  const parcel = title.replace(/^Parcel /, "");
  const run = "0".repeat(63) + "7";
  const rows = out[`GET ${P}/runs 200`];
  rows[rows.length - 1] = { ...rows[rows.length - 1], run_id: run, status: "published" };
  const scenario = "design-fixture";
  out[`GET ${P}/runs/{run_id} 200`] = {
    label: "design fixture",
    manifest: {
      run_id: run, engine_version: "design fixture", git_commit: null, rules: [{ id: "design-fixture", version: "1.0.0", hash: HASH }], assumptions: { id: "design-fixture", version: "2.0.0", hash: HASH },
      layer_snapshots: [], data_snapshot_date: DAY, scenarios: [scenario], geography: "county_fips", horizon_years: 5, draws: 1, seed: 0, outcome_metric: "permits_authorized",
      started_at: `${DAY}T12:00:00Z`, duration_s: 1, status: "published", counties: [], outputs: {}, inputs: [],
    },
    status: "published", stale: false, stale_reasons: [], beta_sweep_status: "not_applicable", state: [],
  };
  out[`GET ${P}/runs/{run_id}/parcels 200`] = [{ parcel_id: parcel, co_no: 11, county_fips: "12001", address: null, city: null, zip: null }];
  const band = { median: 0, p10: 0, p90: 0 };
  out[`GET ${P}/runs/{run_id}/parcels/{co_no}/{parcel_id} 200`] = {
    parcel_id: parcel, co_no: 11, county_fips: "12001", address: null, scenario, results: [], not_computed: [], svg: "",
    summary: null, label: "design fixture",
    card: { line: "", label: "", place: null, sides: [{ scenario: "today", side: "today", yearly_chance: band, homes_5y: band, adu_5y: band, best: null, options: [] }], facts: [], changes: [] },
  };
  return out;
}

/** The W7 map's parcel rectangles: [x, y, w, h, cls] relative to the map frame (256, 56); cls 0 plain, 1 grey (tier-3), 2 the
 *  selected parcel, read from the light PNG at an inset corner (3 px in from the top left, clear of the search box). */
function parcelRects(packDir) {
  const nodes = JSON.parse(readFileSync(join(packDir, "nodes", "light", "w7.json"), "utf8")).nodes;
  const png = PNG.sync.read(readFileSync(join(packDir, "frames", "light", "w7.png")));
  const px = (x, y) => {
    const i = (png.width * Math.min(y, png.height - 1) + Math.min(x, png.width - 1)) << 2;
    return [png.data[i], png.data[i + 1], png.data[i + 2]];
  };
  const near = (a, b) => Math.abs(a[0] - b[0]) + Math.abs(a[1] - b[1]) + Math.abs(a[2] - b[2]) < 30;
  return nodes
    .filter((n) => /Parcel map\[0\]\/Frame\[0\]\/Rectangle\[\d+\]$/.test(n.key))
    .map((n) => {
      const [x, y, w, h] = n.box;
      // A rectangle under the drawer (x >= 1000) is hidden: plain, whatever the drawer draws there.
      const c = x + 3 >= 1000 ? [255, 255, 255] : px(Math.round(x) + 3, Math.round(y) + 3);
      const cls = near(c, [0, 117, 106]) || near(c, [225, 242, 239]) ? 2 : near(c, [174, 187, 195]) ? 1 : 0;
      return [x - 256, y - 56, w, h, cls, n.key.slice("w7/".length)];
    });
}

const BUILDERS = {
  w1(r) {
    const title = r.byKey(/^Main\[0\]\/Content\[0\]\/Frame\[0\]\/[^/]+\[0\]$/);
    const billNo = title.split(" · ")[0];
    const { runs } = sidebar(r);
    const addBill = r.byText(/clauses, read \d/);
    const draftLine = r.byText(/ drafted by /);
    const review = r.byText(/ decided · /);
    const [decided, total] = [num(review, /^(\d+) of/), num(review, /of (\d+) decided/)];
    const pendingIds = /left: (.+)$/.exec(review)?.[1].split(", ") ?? [];
    const nextVersion = /v(\d+\.\d+\.\d+)/.exec(r.byText(/^Commit rules version v/))[1];
    const ready = r.byText(/^Ready with committed rules v/);
    const committed = /committed rules v(\d+\.\d+\.\d+)/.exec(ready)[1];
    const layersLine = r.byText(/ layers · \d+ uses a PROXY/);
    const [nLayers, nProxy] = [num(layersLine, /^(\d+) layers/), num(layersLine, /(\d+) uses a PROXY/)];
    const problems = r.byKey(/^Main\[0\]\/Content\[0\]\/Frame\[1\]\/Frame\[0\]\/R-\d+/).split(/(?<=\.) (?=R-\d+ )/);
    const runRowsDrawn = [1, 2, 3].map((i) => {
      const row = r.all(new RegExp(`^Main\\[0\\]/Content\\[0\\]/Frame\\[1\\]/Frame\\[1\\]/Frame\\[${i}\\]/[^/]+\\[0\\]$`));
      const status = { Published: "published", Variant: "unpublished", Archived: "archived" }[row[2]] ?? "archived";
      return { run_id: /run (\S+)/.exec(row[0])[1], footer: row[1], status };
    });
    const [providerLabel, model] = draftLine.replace(/^\d+ drafted by /, "").split(" · ");
    const proj = project(title, {
      bill: bill(billNo, /^Enrolled/.test(addBill) ? "enrolled" : "filed", dayMonth(addBill)),
      draft: draftInfo(`${YEAR}-10-12T10:00:00Z`),
      rules_versions: [rulesVersion("1.1.0", `${YEAR}-10-12T11:00:00Z`), rulesVersion(committed, `${YEAR}-10-13T11:00:00Z`)],
      published_run_id: runRowsDrawn.find((x) => x.status === "published")?.run_id ?? null,
    });
    const layers = Array.from({ length: nLayers }, (_, i) => ({ id: `design-layer-${i}`, name: "design fixture", status: "ready", coverage: null, snapshot: null, has_data: true, steps: [], problem: null, known_limits: i < nProxy ? ["PROXY"] : [] }));
    return {
      "GET /api/projects 200": [{ id: DESIGN_PROJECT, title, created_at: proj.created_at, label: proj.label, has_bill: true, latest_rules_version: committed, published_run_id: proj.published_run_id, run_count: runs }],
      [`GET ${P} 200`]: proj,
      [`GET ${P}/draft 200`]: draftView(nextVersion, pendingIds.map((id) => rule(id, { status: "pending" })), { approved: decided, pending: total - decided }, problems),
      [`GET ${P}/rules 200`]: proj.rules_versions,
      [`GET ${P}/runs 200`]: runRows(runs, runRowsDrawn),
      "GET /api/jobs 200": [],
      "GET /api/layers 200": layers,
      [`GET ${P}/compile/log 200`]: compileLog(providerLabel, model, [["split", num(addBill, /(\d+) clauses/)], ["extract", num(draftLine, /^(\d+) drafted/)]]),
    };
  },
  w2(r, failed = false) {
    const title = r.byKey(/Workbench sidebar\[0\]\/Frame\[1\]\/Frame\[0\]\/(?!Project\[0\])[^/]+\[0\]$/);
    const billNo = title.split(" · ")[0];
    const { left, runs } = sidebar(r);
    const meta = r.byKey(/^Main\[0\]\/Content\[0\]\/Frame\[0\]\/Frame\[0\]\/Frame\[0\]\/(UF|[^D])[^/]*\[0\]$/);
    const [providerLabel, model] = meta.split(" · ");
    const steps = compileSteps(r, failed);
    const checked = num(r.byKey(/Content\[0\]\/Frame\[1\]\/Frame\[0\]\/Button\[0\]\/Label\[0\]$/), /\((\d+) checked\)/);
    steps[3].count = checked;
    const draftRules = drafted(r);
    let clock;
    let jobBody;
    if (failed) {
      const finished = at(/at (\d\d:\d\d:\d\d)/.exec(meta)[1]);
      const reason = r.byKey(/^Main\[0\]\/Content\[0\]\/Error\[0\]\/[^/]+\[0\]$|Frame\[0\]\/Error\[0\]\/[^/]+\[0\]$/);
      const total = num(r.byKey(/Error\[0\]\/Frame\[0\]\/Button\[1\]\/Label\[0\]$/), /(\d+) drafted/);
      clock = finished;
      jobBody = job("failed", steps, minus(finished, 190), { finished_at: finished, error: { code: "provider_error", reason, items: [] } });
      return {
        clock,
        responses: {
          [`GET ${P} 200`]: project(title, { bill: bill(billNo, "enrolled", `${YEAR}-10-12T09:00:00Z`), draft: draftInfo(`${YEAR}-10-12T10:00:00Z`) }),
          [`GET ${P}/draft 200`]: draftView("1.3.0", draftRules, { approved: total - left, pending: left }),
          [`GET ${P}/runs 200`]: runRows(runs),
          "GET /api/jobs 200": [jobBody],
          "GET /api/layers 200": [READY_LAYER],
          [`GET ${P}/compile/log 200`]: compileLog(providerLabel, model, []),
        },
      };
    }
    const started = at(/started (\d\d:\d\d)/.exec(meta)[1]);
    clock = new Date(Date.parse(started) + secs(/· ([^·]+)$/.exec(meta)[1]) * 1000).toISOString().replace(".000Z", "Z");
    jobBody = job("running", steps, started);
    return {
      clock,
      responses: {
        [`GET ${P} 200`]: project(title, { bill: bill(billNo, "enrolled", `${YEAR}-10-12T09:00:00Z`), draft: draftInfo(`${YEAR}-10-12T10:00:00Z`) }),
        [`GET ${P}/draft 200`]: draftView("1.3.0", draftRules, { approved: Math.max(draftRules.length - left, 0), pending: left }),
        [`GET ${P}/runs 200`]: runRows(runs),
        "GET /api/jobs 200": [jobBody],
        "GET /api/layers 200": [READY_LAYER],
        [`GET ${P}/compile/log 200`]: compileLog(providerLabel, model, []),
      },
    };
  },
  w2b(r) {
    return BUILDERS.w2(r, true);
  },
  // WP2: W3 and its dialog frames (W3c commit, W3d reject, W3e edit). The dialogs' writes return the destination frame's body (links.json:
  // every dialog button leads back to W3), so a write in the Vite mode figma changes nothing.
  w3(r) {
    return reviewFrame(r);
  },
  w3c(r) {
    return reviewFrame(r, "commit");
  },
  w3d(r) {
    return reviewFrame(r, "patch");
  },
  w3e(r) {
    return reviewFrame(r, "patch");
  },
  // WP3: W5 check and run, W6 static results, and W6-rerunning (the pending-state source only; F6 builds that frame).
  w5(r) {
    return runFrame(r, "w5");
  },
  w8(r) {
    return settingsFrame(r);
  },
  w7(r) {
    return parcelFrame(r);
  },
  // V28b WP2a (W4, layers only): the project shell responses; figma mode draws the layer rows from the frame's own texts.
  w4(r) {
    return shellResponses(r);
  },
  w6(r) {
    return runFrame(r, "w6");
  },
  "w6-rerunning"(r) {
    return runFrame(r, "w6-rerunning");
  },
  m8(r) {
    const billNo = r.byKey(/^Phone top bar\[0\]\/Frame\[2\]\/[^/]+\[0\]$/);
    const [decided, total] = (/(\d+) of (\d+)/.exec(r.byKey(/^Scroll\[0\]\/Frame\[0\]\/\d+ of \d+\[0\]$/)) ?? []).slice(1).map(Number);
    const clause = r.byKey(/Clause quote\[0\]\/Frame\[0\]\/Frame\[0\]\/Section\[0\]$/).replace(/^§\s*/, "");
    const [lineStart, lineEnd] = (/lines (\d+) to (\d+)/.exec(r.byKey(/Clause quote\[0\]\/Frame\[0\]\/Source\[0\]$/)) ?? []).slice(1).map(Number);
    const quote = r.byKey(/Clause quote\[0\]\/Frame\[1\]\/Quote\[0\]$/).replace(/^[“"]|[”"]$/g, "");
    const [id, field] = r.byKey(/^Scroll\[0\]\/Frame\[1\]\/R-\d+[^/]*\[0\]$/).split(" · ");
    const note = r.byKey(/^Scroll\[0\]\/Frame\[1\]\/(?!R-|Value|Frame)[^/]+\[0\]$/);
    const value = r.byKey(/^Scroll\[0\]\/Frame\[1\]\/Value[^/]*\[0\]$/).replace(/^Value: /, "");
    const rating = /rating: (\w+)/.exec(r.byKey(/^Scroll\[0\]\/Frame\[1\]\/Frame\[0\]\/[^/]+\[0\]$/))[1];
    const confidence = { low: 0.3, medium: 0.6, high: 0.9 }[rating];
    const proj = project(billNo, { bill: bill(billNo, "enrolled", `${YEAR}-10-12T09:00:00Z`), draft: draftInfo(`${YEAR}-10-12T10:00:00Z`) });
    const view = draftView(
      "1.3.0",
      [rule(id, { field, note, value, unit: "none", evidence_quote: quote, confidence, status: "pending", citation: { clause, line_start: lineStart, line_end: lineEnd } })],
      { approved: decided, pending: total - decided },
    );
    return {
      [`GET ${P} 200`]: proj,
      [`GET ${P}/draft 200`]: view,
      // WP2: M8 has no outgoing link for its decisions; a write changes nothing and returns the same draft.
      [`GET ${P}/rules 200`]: [],
      [`GET ${P}/runs 200`]: [],
      "GET /api/jobs 200": [],
      "GET /api/layers 200": [READY_LAYER],
      [`PATCH ${P}/draft/rules/{rule_id} 200`]: view,
    };
  },
};

/** The routes.json entry of a frame, for its route, state and viewport (the transport picks the fixture by them). */
function routeOf(routes, slug) {
  const e = routes.find((x) => x.frame === slug);
  return e ? { route: e.route, state_id: e.state_id ?? "default", viewport: { width: e.viewport.width, height: e.viewport.height } } : null;
}

/**
 * Adds the "workbench" section ({route, state_id, viewport, clock, time_zone, responses}) to each F5 frame fixture in outDir/workbench/.
 * frames: [{frame, texts}] from strings/light. A frame whose strings do not parse is reported and left without responses (the F5 schema
 * test then fails on it, so nothing is skipped silently). Returns the slugs written.
 */
export function writeWorkbenchFixtures(outDir, frames, packDir) {
  PACK_DIR = packDir;
  const routesPath = join(packDir, "routes.json");
  const routes = existsSync(routesPath) ? JSON.parse(readFileSync(routesPath, "utf8")).routes ?? [] : [];
  const done = [];
  for (const [slug, build] of Object.entries(BUILDERS)) {
    const fr = frames.find((f) => f.frame === slug);
    if (!fr) continue;
    const file = join(outDir, "workbench", `${slug}.json`);
    const body = existsSync(file) ? JSON.parse(readFileSync(file, "utf8")) : { _about: "Workbench design fixture (Session F5 WP1); gitignored, Vite mode figma only.", frame: slug, data: [], copy_count: 0 };
    try {
      const out = build(reader(slug, fr.texts ?? []));
      const responses = out.responses ?? out;
      body.workbench = { ...routeOf(routes, slug), clock: out.clock ?? `${DAY}T12:00:00Z`, time_zone: "UTC", responses };
      if (slug === "w7") body.rects = parcelRects(packDir);
      done.push(slug);
    } catch (e) {
      if (!(e instanceof Missing)) throw e;
      console.error(`fixtures:design: workbench ${slug}: ${e.message}; no responses written`);
    }
    writeFileSync(file, `${JSON.stringify(body, null, 1)}\n`);
  }
  return done;
}

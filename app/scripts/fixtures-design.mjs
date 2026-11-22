// `pnpm fixtures:design`: turns docs/design/figma-v2/strings/light/*.json into the design fixture app/src/fixtures/design-v2/ (public frames)
// and app/src/fixtures/design-v2/workbench/ (w* frames), tagging each visible text node copy (a literal a component renders) or data (written to the fixture).
// Session F1 made it (WP3, RUNBOOK-v3 F1). The output is gitignored and pre-commit refuses it; it loads only in the Vite mode figma.
//
// Options: --strings <dir> --out <dir> --owners <later-owners.json> --schema <figure.v1.json | none>.
// Without --schema it uses the first `git ls-files '*figure.v1.json'`; with a schema, data fields the schema lacks move to
// later-fields.json as {frame, key, node, value, owner} (node = the text's data-figma-key, V09), owner from later-owners.json (a key with no owner stops the run).
import { execFileSync } from "node:child_process";
import { existsSync, mkdirSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { grepEligible, leakPattern } from "./fixture-grep.mjs";
import { writeWorkbenchFixtures } from "./workbench-fixtures.mjs";

const APP = join(dirname(fileURLToPath(import.meta.url)), "..");
const REPO = join(APP, "..");
// F2 and F5 own the tags that alias to an existing Figure key (V09 decision 2026-11-07: run_id, fips, number, range).
const OWNERS = ["F2", "F5", "V28", "V28b", "V29", "V30", "V33"];

// The 67 Florida counties (public list, U.S. Census county names); a text is a county value when it is exactly a name or "<name> County".
const COUNTIES = [
  "Alachua", "Baker", "Bay", "Bradford", "Brevard", "Broward", "Calhoun", "Charlotte", "Citrus", "Clay", "Collier", "Columbia", "DeSoto",
  "Dixie", "Duval", "Escambia", "Flagler", "Franklin", "Gadsden", "Gilchrist", "Glades", "Gulf", "Hamilton", "Hardee", "Hendry", "Hernando",
  "Highlands", "Hillsborough", "Holmes", "Indian River", "Jackson", "Jefferson", "Lafayette", "Lake", "Lee", "Leon", "Levy", "Liberty",
  "Madison", "Manatee", "Marion", "Martin", "Miami-Dade", "Monroe", "Nassau", "Okaloosa", "Okeechobee", "Orange", "Osceola", "Palm Beach",
  "Pasco", "Pinellas", "Polk", "Putnam", "St. Johns", "St. Lucie", "Santa Rosa", "Sarasota", "Seminole", "Sumter", "Suwannee", "Taylor",
  "Union", "Volusia", "Wakulla", "Walton", "Washington",
];
const esc = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const COUNTY = new RegExp(`(^(${COUNTIES.map(esc).join("|")})$)|\\b(${COUNTIES.map(esc).join("|")}) County\\b`);
const MONTH = "(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\\.?";
const DATE = new RegExp(`\\b(\\d{1,2} ${MONTH} \\d{4}|${MONTH} \\d{1,2},? \\d{4}|${MONTH} \\d{4}|\\d{4}-\\d{2}-\\d{2})\\b`);
const CANNOT_HEADING = /could not check|cannot tell you|cannot say/i;

function args(argv) {
  const out = {};
  for (let i = 0; i < argv.length; i += 2) {
    if (!argv[i].startsWith("--")) throw new Error(`fixtures:design: unexpected argument ${argv[i]}`);
    out[argv[i].slice(2)] = argv[i + 1];
  }
  return out;
}

/** Key segments after the frame slug; a layer name may hold "/", so a segment always ends in [n]. */
function segments(key, frame) {
  const rest = key.startsWith(`${frame}/`) ? key.slice(frame.length + 1) : key;
  return [...rest.matchAll(/(.*?\[\d+\])(?:\/|$)/g)].map((m) => m[1]);
}

/** Digits that are not data: the brand name, the "8 in 10" interval wording and a numbered section heading. */
function hasDataDigit(s) {
  const t = s.replace(/Bill2Parcel/g, "").replace(/\b8 in 10\b/g, "");
  if (!/\d/.test(t)) return false;
  return !/^\d+\.\s+[^\d]+$/.test(t.trim());
}

// Status and badge labels of the app vocabulary (app/src/api/vocab.ts, generated from engine/b2p/vocab.yaml by V09). A frame text equal
// to one is copy: the stamp and badge components render it from vocab.ts (DC-19), so it is never a data value (V09, 2026-11-08).
const VOCAB_TS = join(APP, "src", "api", "vocab.ts");
export const VOCAB_LABELS = new Set(
  existsSync(VOCAB_TS) ? [...readFileSync(VOCAB_TS, "utf8").matchAll(/\blabel: "((?:[^"\\]|\\.)*)"/g)].map((m) => JSON.parse(`"${m[1]}"`)) : [],
);

/** Tags one frame's visible texts; returns [{key, characters, tag: "copy" | "data", field}]. */
export function tagFrame(frame, texts) {
  const visible = texts.filter((t) => t.visible !== false && typeof t.characters === "string");
  const parentOf = (t) => segments(t.key, frame).slice(0, -1).join("/");
  // cannot_say: texts after a "could not check" heading inside the heading's section (its parent, lifted past a Heading row / Frame[0] wrapper).
  const cannot = new Set();
  visible.forEach((t, i) => {
    if (!CANNOT_HEADING.test(t.characters)) return;
    const segs = segments(t.key, frame).slice(0, -1);
    while (segs.length > 1 && /^(Heading row|Frame)\[0\]$|^Heading row\[\d+\]$/.test(segs[segs.length - 1])) segs.pop();
    const prefix = segs.join("/");
    for (const u of visible.slice(i + 1)) {
      if (!segments(u.key, frame).join("/").startsWith(`${prefix}/`) && prefix !== "") break;
      if (/^\d+\.\s/.test(u.characters) || CANNOT_HEADING.test(u.characters)) break;
      cannot.add(u.key);
    }
  });
  // Line-numbered bill text: a long text starting lower-case or with "(" whose parent also holds a bare line number.
  const numbered = new Set(visible.filter((t) => /^\d{2,4}$/.test(t.characters.trim())).map(parentOf));
  return visible.map((t) => {
    const s = t.characters;
    const segs = segments(t.key, frame);
    let field = null;
    if (cannot.has(t.key)) field = "cannot_say";
    else if (/^[“‘"]/.test(s.trim()) || (segs.some((x) => /^Clause quote\[/.test(x)) && /^Quote\[/.test(segs[segs.length - 1] ?? ""))) field = "clause_text";
    else if (numbered.has(parentOf(t)) && s.trim().length >= 25 && /^[a-z(]/.test(s.trim())) field = "clause_text";
    // A bare field-name label ("run_hash" alone, the D7/M12 key column) is copy, not a value (F2, team lead ruling 2026-11-08).
    else if (s.trim() === "run_hash") field = null;
    else if (/run_hash|\b[0-9a-f]{4,}…[0-9a-f]{4,}\b|\b[0-9a-f]{12,}\b/.test(s)) field = "run_hash";
    else if (/\b[Rr]un \d{3,}\b/.test(s)) field = "run_id";
    else if (/\bFIPS \d{5}\b/.test(s)) field = "fips";
    else if (DATE.test(s)) field = "date";
    else if (/\d[\d,.]*%?\s*(to|–)\s*\d|\bbetween [\d,.]+ and [\d,.]+/.test(s)) field = "range";
    else if (COUNTY.test(s)) field = "county";
    else if (VOCAB_LABELS.has(s.trim())) field = null;
    else if (hasDataDigit(s)) field = "number";
    return { key: t.key, characters: s, tag: field ? "data" : "copy", field };
  });
}

/** Every property name declared anywhere in a JSON Schema. */
function schemaFields(schema) {
  const out = new Set();
  const walk = (n) => {
    if (!n || typeof n !== "object") return;
    if (n.properties && typeof n.properties === "object") for (const k of Object.keys(n.properties)) out.add(k);
    for (const v of Object.values(n)) walk(v);
  };
  walk(schema);
  return out;
}

function defaultSchema() {
  try {
    const hit = execFileSync("git", ["ls-files", "*figure.v1.json"], { cwd: REPO, encoding: "utf8" }).split("\n").find(Boolean);
    return hit ? join(REPO, hit) : null;
  } catch {
    return null;
  }
}

function fail(msg) {
  console.error(`fixtures:design: ${msg}`);
  process.exit(1);
}

function main() {
  const a = args(process.argv.slice(2));
  const stringsDir = resolve(a.strings ?? join(REPO, "docs/design/figma-v2/strings/light"));
  const outDir = resolve(a.out ?? join(APP, "src/fixtures/design-v2"));
  const ownersPath = resolve(a.owners ?? join(APP, "src/fixtures/later-owners.json"));
  const schemaPath = a.schema === "none" ? null : a.schema ? resolve(a.schema) : defaultSchema();
  if (!existsSync(stringsDir)) fail(`strings folder ${stringsDir} is missing (restore the design pack, RUNBOOK-v3 section 1)`);

  const owners = existsSync(ownersPath) ? JSON.parse(readFileSync(ownersPath, "utf8")) : {};
  for (const [k, v] of Object.entries(owners)) {
    if (k.startsWith("_")) continue;
    if (!OWNERS.includes(v)) fail(`owner ${v} for ${k} in ${ownersPath} is not one of ${OWNERS.join(", ")}`);
  }

  const frames = readdirSync(stringsDir).filter((f) => f.endsWith(".json")).sort().map((f) => JSON.parse(readFileSync(join(stringsDir, f), "utf8")));
  if (frames.length === 0) fail(`no strings/*.json in ${stringsDir}; the design fixture would be empty`);
  const tagged = frames.map((fr) => ({ frame: fr.frame, nodes: tagFrame(fr.frame, fr.texts ?? []) }));

  // A string can never be both: a copy string equal to a data value, or a data value inside a copy string, stops the run.
  const copy = new Set(tagged.flatMap((t) => t.nodes.filter((n) => n.tag === "copy").map((n) => n.characters.trim())));
  const data = tagged.flatMap((t) => t.nodes.filter((n) => n.tag === "data").map((n) => ({ frame: t.frame, ...n })));
  const clashes = [];
  for (const d of data) {
    const v = d.characters.trim();
    if (copy.has(v)) clashes.push(`copy string "${v}" appears in a data field (${d.frame} ${d.field})`);
    else if (grepEligible(v)) {
      const re = leakPattern(v);
      const host = [...copy].find((c) => re.test(c));
      if (host) clashes.push(`data value "${v}" (${d.frame} ${d.field}) appears inside copy string "${host}"`);
    }
  }
  if (clashes.length) fail(`copy/data clash, fix the tagging rules:\n  ${[...new Set(clashes)].join("\n  ")}`);

  let known = null;
  if (schemaPath) known = schemaFields(JSON.parse(readFileSync(schemaPath, "utf8")));
  else console.log("fixtures:design: figure.v1.json absent (V09 not merged); later-fields split skipped");

  const later = [];
  const missingOwner = new Set();
  rmSync(outDir, { recursive: true, force: true });
  mkdirSync(join(outDir, "workbench"), { recursive: true });
  let dataCount = 0;
  let copyCount = 0;
  for (const t of tagged) {
    const fields = [];
    for (const n of t.nodes) {
      if (n.tag !== "data") continue;
      // The note's design-only prose and formatted citation use the later-field reader.
      let field = n.field;
      if (known && (t.frame === "d8" || t.frame === "m13")) {
        if (field === "cannot_say") field = "note_caveat";
        if (field === "run_hash" && n.characters.startsWith("Cite:")) {
          field = "note_citation";
          // The gate reads bill and run aliases from the frame's data fields.
          for (const [alias, pattern] of [["number", /\bHB \d+\b/], ["run_id", /\brun \d{3,}\b/i]]) {
            const value = n.characters.match(pattern)?.[0];
            if (value) fields.push({ key: n.key, field: alias, value });
          }
        }
      }
      if (known && !known.has(field)) {
        if (!owners[field]) missingOwner.add(field);
        later.push({ frame: t.frame, key: field, node: n.key, value: n.characters, owner: owners[field] });
      } else fields.push({ key: n.key, field: n.field, value: n.characters });
    }
    const copies = t.nodes.filter((n) => n.tag === "copy").length;
    dataCount += t.nodes.length - copies;
    copyCount += copies;
    const body = { _about: "Design fixture made by pnpm fixtures:design (Session F1) from the private design pack; gitignored, Vite mode figma only.", frame: t.frame, data: fields, copy_count: copies };
    writeFileSync(join(outDir, t.frame.startsWith("w") ? "workbench" : "", `${t.frame}.json`), `${JSON.stringify(body, null, 1)}\n`);
  }
  if (missingOwner.size) fail(`no owner in ${ownersPath} for: ${[...missingOwner].sort().join(", ")} (owner must be one of ${OWNERS.join(", ")})`);
  writeFileSync(join(outDir, "later-fields.json"), `${JSON.stringify(later, null, 1)}\n`);
  writeWorkbenchFixtures(outDir, frames, resolve(stringsDir, "..", "..")); // Session F5 (WP1): API response bodies for the workbench frames.
  console.log(`fixtures:design: ${tagged.length} frames, ${dataCount} data fields, ${copyCount} copy nodes, ${later.length} later fields -> ${outDir}`);
}

main();

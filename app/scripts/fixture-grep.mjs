// Shared rules for "which design-fixture data values may never reach the production dist" (RUNBOOK-v3 section 5.0 fixture privacy).
// fixtures-design.mjs uses them to refuse a data value that hides inside a copy string; the dist fixture-grep test uses them on dist/.
// Session F1 made it (WP3); the F1 resume run applied team lead decision D3 (2026-11-02): every value of 4 characters or more is
// grepped, decimals and percentages included ("1.25", "0.50", "100%"); values under 4 characters are skipped; a bare number matches as a
// whole token only; a value is exempt only when it exactly equals a county name in the shipped map data file app/src/map/flMapData.ts,
// read from that file at run time (the map ships the real county names, public Census names, not fixture numbers).
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const esc = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const NUMBER = /^[+\-\u2212]?[\d.,]+%?$/;
/** The shipped map data file whose county names are the only exemption. */
// import.meta.dirname is unset under the vitest jsdom environment (its import.meta.url is not a file URL); fall back to the app folder.
const HERE = import.meta.dirname ?? (import.meta.url.startsWith("file:") ? dirname(fileURLToPath(import.meta.url)) : join(process.cwd(), "scripts"));
export const MAP_DATA = join(HERE, "..", "src", "map", "flMapData.ts");

let cached = null;
/** County names in the map data file ("name":"..." entries of the county records), parsed from the file at run time. */
export function loadCountyNames(file = MAP_DATA) {
  if (file === MAP_DATA && cached) return cached;
  const names = new Set([...readFileSync(file, "utf8").matchAll(/"name"\s*:\s*"([^"\\]+)"/g)].map((m) => m[1]));
  if (file === MAP_DATA) cached = names;
  return names;
}

/** True when the value is grepped: 4 characters or more and not exactly a county name of the shipped map data. */
export function grepEligible(value, counties = loadCountyNames()) {
  const s = value.trim();
  return s.length >= 4 && !counties.has(s);
}

/** The ways a string can be spelled inside a JS or CSS bundle: as is, JSON-escaped, and with every non-ASCII char as \\uXXXX. */
function spellings(s) {
  const json = JSON.stringify(s).slice(1, -1);
  const ascii = json.replace(/[\u0080-￿]/g, (c) => `\\u${c.charCodeAt(0).toString(16).padStart(4, "0")}`);
  return [...new Set([s, json, ascii])];
}

/** A regex that finds the value; numbers (digits, commas, dots) only as whole tokens, never inside a longer number. */
export function leakPattern(value) {
  const s = value.trim();
  const alts = spellings(s).map(esc).join("|");
  // Whole token: not glued to a letter, digit, escape (\\u2026), U+ range, sign or decimal part on either side.
  return NUMBER.test(s) ? new RegExp(`(?<![0-9A-Za-z_\\\\+.$-])(?:${alts})(?![0-9A-Za-z_]|\\.[0-9])`) : new RegExp(alts);
}

/** Returns the eligible values found in the text, each once. */
export function findLeaks(text, values, counties = loadCountyNames()) {
  const out = [];
  for (const v of new Set(values)) if (grepEligible(v, counties) && leakPattern(v).test(text)) out.push(v);
  return out;
}

// Sizing declarations whose numbers are layout, not data (F1 resume; the dist test drops them before the D3 grep, approved by the team lead 2026-11-02, decision 3).
const SIZE_PROPS = "(?:-webkit-)?(?:text-size-adjust|line-height|flex-basis|(?:max-|min-)?(?:width|height))|lineHeight|flexBasis|(?:max|min)(?:Width|Height)";
const CSS_DECL = new RegExp(`([{;\\s])(${SIZE_PROPS})\\s*:\\s*[^;}"'\`]*`, "g");
const LENGTHS = "[0-9.%a-z(), +\\-]*";
// CSS text inside a JS string (a <style> body): an unquoted length value that ends a declaration (; or }), never a JS object value (,).
const CSS_IN_JS = new RegExp(`([{;\\s])(${SIZE_PROPS})\\s*:\\s*(?:[0-9.%a-z+\\-]+|[a-z]+\\([^()"'\`]*\\))(?=[;}])`, "g");
const JS_DECL = new RegExp(`([{,\\s])(${SIZE_PROPS})\\s*:\\s*(\`${LENGTHS}\`|"${LENGTHS}"|'${LENGTHS}')`, "g");

/** The text with the value of every sizing declaration removed: unquoted CSS values in a stylesheet, quoted length values in JS style objects. */
export function stripLayoutValues(text, kind) {
  return kind === "css" ? text.replace(CSS_DECL, "$1$2:") : text.replace(JS_DECL, "$1$2:``").replace(CSS_IN_JS, "$1$2:");
}

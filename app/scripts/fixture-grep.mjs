// Shared rules for "which design-fixture data values may never reach the production dist" (RUNBOOK-v3 section 5.0 fixture privacy).
// fixtures-design.mjs uses them to refuse a data value that hides inside a copy string; the dist fixture-grep test uses them on dist/.
// Session F1 made it (WP3). Values shorter than 4 characters are skipped (a bare number counts its digits only, so "100%" or "1.25"
// is skipped); a bare number matches as a whole token only; a value that is exactly a Florida county name is skipped, because the
// map ships the real county names (public Census names, not fixture numbers).

const esc = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const NUMBER = /^[+\-\u2212]?[\d.,]+%?$/;
const COUNTIES = new Set(["Alachua", "Baker", "Bay", "Bradford", "Brevard", "Broward", "Calhoun", "Charlotte", "Citrus", "Clay", "Collier",
  "Columbia", "DeSoto", "Dixie", "Duval", "Escambia", "Flagler", "Franklin", "Gadsden", "Gilchrist", "Glades", "Gulf", "Hamilton", "Hardee",
  "Hendry", "Hernando", "Highlands", "Hillsborough", "Holmes", "Indian River", "Jackson", "Jefferson", "Lafayette", "Lake", "Lee", "Leon",
  "Levy", "Liberty", "Madison", "Manatee", "Marion", "Martin", "Miami-Dade", "Monroe", "Nassau", "Okaloosa", "Okeechobee", "Orange",
  "Osceola", "Palm Beach", "Pasco", "Pinellas", "Polk", "Putnam", "St. Johns", "St. Lucie", "Santa Rosa", "Sarasota", "Seminole", "Sumter",
  "Suwannee", "Taylor", "Union", "Volusia", "Wakulla", "Walton", "Washington"]);

/** True when the value is grepped: 4 characters or more (4 digits for a bare number) and not exactly a county name. */
export function grepEligible(value) {
  const s = value.trim();
  if (COUNTIES.has(s)) return false;
  return NUMBER.test(s) ? s.replace(/\D/g, "").length >= 4 : s.length >= 4;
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
export function findLeaks(text, values) {
  const out = [];
  for (const v of new Set(values)) if (grepEligible(v) && leakPattern(v).test(text)) out.push(v);
  return out;
}

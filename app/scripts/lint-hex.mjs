// Lint: no raw hex colour in app/src outside kit/tokens.css and kit/tokens.gen.css (RUNBOOK-v3 F1 Lint line), so every colour comes from a token.
// It scans .ts, .tsx, .js, .jsx, .mjs, .css and .svg files, which covers inline SVG and JSX fill/stroke props; it prints file:line for each hit and exits 1.
// Session F1 made it (WP1). Usage: `pnpm lint:hex` (app/src) or `node scripts/lint-hex.mjs <dir>`; `make lint` runs it.
import { readdirSync, readFileSync, statSync } from "node:fs";
import { dirname, join, relative, sep } from "node:path";
import { fileURLToPath } from "node:url";

const APP = join(dirname(fileURLToPath(import.meta.url)), "..");
const root = process.argv[2] ?? join(APP, "src");
const ALLOWED = new Set([join("kit", "tokens.css"), join("kit", "tokens.gen.css")]);
const EXT = /\.(ts|tsx|js|jsx|mjs|css|svg)$/;
// A hex colour: # then 3, 4, 6 or 8 hex digits, not glued to a word on either side.
const HEX = /(^|[^\w&])#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{4}|[0-9a-fA-F]{3})(?![\w-])/;

function walk(dir) {
  const out = [];
  for (const name of readdirSync(dir)) {
    if (name === "node_modules") continue;
    const p = join(dir, name);
    if (statSync(p).isDirectory()) out.push(...walk(p));
    else if (EXT.test(name)) out.push(p);
  }
  return out;
}

const hits = [];
for (const file of walk(root)) {
  const rel = relative(root, file);
  if (ALLOWED.has(rel)) continue;
  readFileSync(file, "utf8").split("\n").forEach((line, i) => {
    if (HEX.test(line)) hits.push(`${rel.split(sep).join("/")}:${i + 1}: ${line.trim().slice(0, 120)}`);
  });
}
if (hits.length) {
  console.error(`lint-hex: raw hex colour outside kit/tokens.css and kit/tokens.gen.css; use a token (var(--...)):\n${hits.join("\n")}`);
  process.exit(1);
}
console.log("lint-hex: ok");

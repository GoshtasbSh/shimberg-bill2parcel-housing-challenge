// Turns the exported Figma icons (docs/design/figma-v2/icons/*.svg) into React components in app/src/kit/figma-icons/, never redrawing them.
// SVGO runs only plugins that leave geometry alone (no convertPathData, mergePaths, convertShapeToPath, cleanupNumericValues or removeViewBox); a custom plugin swaps every fill and stroke for currentColor (one-colour icon) or var(--token) per part, using the variables bound in icons/INDEX.json, and an UNBOUND paint stops the build.
// Session F1 made it (WP1). Usage: `pnpm icons` writes the files; `--check` fails if the committed files differ.
import { existsSync, mkdirSync, readdirSync, readFileSync, rmSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { optimize } from "svgo";

const APP = join(dirname(fileURLToPath(import.meta.url)), "..");
const SRC = join(APP, "..", "docs/design/figma-v2/icons");
const OUT = join(APP, "src/kit/figma-icons");

const prop = (name) => `--${name.toLowerCase().replace(/[/ ]+/g, "-")}`;
const pascal = (slug) => slug.split("-").map((w) => w[0].toUpperCase() + w.slice(1)).join("");
const SHAPES = new Set(["path", "circle", "rect", "line", "polyline", "polygon", "ellipse"]);

function fail(msg) {
  console.error(`icons: ${msg}`);
  process.exit(1);
}

/** Paint plan per icon: { colours: [{ kind, hex, token }...] per shape in document order, single: token | null }. */
function plan(index, plantUnbound) {
  if (index.unbound.length || plantUnbound) fail(`UNBOUND paint(s) in icons/INDEX.json: ${plantUnbound ? "planted by --plant-unbound" : JSON.stringify(index.unbound)}. The team lead decides (v3-e); never guess a nearest token.`);
  const out = new Map();
  for (const icon of index.icons) {
    const parts = [];
    for (const node of icon.nodes) {
      for (const p of node.paints) {
        if (!p.visible) continue;
        if (!p.boundVariable) fail(`UNBOUND ${p.kind} on ${icon.name} node ${node.id}`);
        parts.push({ kind: p.kind, hex: p.Light.toUpperCase(), token: prop(p.boundVariable.name) });
      }
    }
    const tokens = new Set(parts.map((p) => p.token));
    out.set(icon.svg, { parts, single: tokens.size === 1 ? [...tokens][0] : null });
  }
  return out;
}

/** SVGO plugin: replace each hex fill/stroke with currentColor or var(--token), checking it against INDEX.json. */
function paintPlugin(file, p) {
  let shape = 0;
  return {
    name: "b2pPaintTokens",
    fn: () => ({
      element: {
        enter(node) {
          const isShape = SHAPES.has(node.name);
          for (const attr of ["fill", "stroke"]) {
            const v = node.attributes[attr];
            if (v === undefined || v === "none") continue;
            const hex = v.toUpperCase();
            const kind = attr === "fill" ? "fill" : "stroke";
            const part = p.parts.filter((x) => x.kind === kind)[p.single ? 0 : shape] ?? p.parts.find((x) => x.kind === kind);
            if (!part) fail(`${file}: ${attr}=${v} has no bound paint in INDEX.json (UNBOUND)`);
            if (part.hex !== hex) fail(`${file}: ${attr}=${v} differs from INDEX.json ${part.token} Light value ${part.hex}`);
            node.attributes[attr] = p.single ? "currentColor" : `var(${part.token})`;
            // Figma keeps an icon's stroke weight when an instance is resized (a 14 px icon still draws 1.75 px lines; WP2 component gate).
            if (attr === "stroke") node.attributes["vector-effect"] = "non-scaling-stroke";
          }
          if (isShape) shape++;
        },
      },
    }),
  };
}

function toJsx(svg) {
  return svg
    .replace(/ xmlns="[^"]*"/, "")
    .replace(/ ([a-z]+)-([a-z]+)=/g, (_, a, b) => ` ${a}${b[0].toUpperCase()}${b.slice(1)}=`)
    .replace(/<svg ([^>]*)>/, (_, a) => `<svg ${a.replace(/\s*\b(width|height)="[^"]*"/g, "").trim()} width={size} height={size} aria-hidden="true" focusable="false" {...props}>`);
}

export function build(plantUnbound = false) {
  const index = JSON.parse(readFileSync(join(SRC, "INDEX.json"), "utf8"));
  const plans = plan(index, plantUnbound);
  const files = new Map();
  const names = [];
  const svgs = readdirSync(SRC).filter((f) => f.endsWith(".svg")).sort();
  for (const file of svgs) {
    const p = plans.get(file);
    if (!p) fail(`${file} is not listed in icons/INDEX.json`);
    const src = readFileSync(join(SRC, file), "utf8");
    const { data } = optimize(src, {
      multipass: false,
      js2svg: { pretty: false },
      plugins: ["removeDoctype", "removeXMLProcInst", "removeComments", "removeMetadata", "removeEditorsNSData", "cleanupAttrs", paintPlugin(file, p)],
    });
    const slug = file.replace(/\.svg$/, "");
    const name = `Icon${pascal(slug)}`;
    names.push([slug, name]);
    const how = p.single ? `one-colour icon (${p.single}): it paints with currentColor, so the parent sets color: var(${p.single})` : "multi-colour icon: each part paints with its bound var(--token)";
    files.set(`${slug}.tsx`, [
      `// Figma icon "${slug}", generated by app/scripts/icons.mjs from docs/design/figma-v2/icons/${file}; do not edit, run \`pnpm icons\`.`,
      `// A ${how}. Session F1 made it.`,
      'import type { SVGProps } from "react";',
      "",
      `export function ${name}({ size = 24, ...props }: SVGProps<SVGSVGElement> & { size?: number }): React.JSX.Element {`,
      `  return ${toJsx(data)};`,
      "}",
      "",
    ].join("\n"));
  }
  files.set("index.ts", [
    "// Index of the generated Figma icon components (app/scripts/icons.mjs); do not edit, run `pnpm icons`.",
    "// FIGMA_ICONS maps each Figma icon name (Icon/<slug>) to its component. Session F1 made it.",
    ...names.map(([slug, name]) => `import { ${name} } from "./${slug}";`),
    "",
    `export { ${names.map(([, n]) => n).join(", ")} };`,
    "",
    "export const FIGMA_ICONS = {",
    ...names.map(([slug, name]) => `  "${slug}": ${name},`),
    "} as const;",
    "",
    "export type FigmaIconName = keyof typeof FIGMA_ICONS;",
    "",
  ].join("\n"));
  return files;
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const args = new Set(process.argv.slice(2));
  if (!existsSync(join(SRC, "INDEX.json"))) {
    console.log("icons: docs/design/figma-v2/icons is absent; restore the design pack from private-docs (RUNBOOK-v3 section 2). Nothing generated.");
    process.exit(0);
  }
  const files = build(args.has("--plant-unbound"));
  if (args.has("--check")) {
    const have = existsSync(OUT) ? readdirSync(OUT).sort() : [];
    const stale = [...files].filter(([f, text]) => !existsSync(join(OUT, f)) || readFileSync(join(OUT, f), "utf8") !== text).map(([f]) => f);
    const extra = have.filter((f) => !files.has(f));
    if (stale.length || extra.length) fail(`app/src/kit/figma-icons is stale (${[...stale, ...extra].join(", ")}); run \`pnpm icons\`.`);
    console.log("icons: ok");
  } else {
    rmSync(OUT, { recursive: true, force: true });
    mkdirSync(OUT, { recursive: true });
    for (const [f, text] of files) writeFileSync(join(OUT, f), text);
    console.log(`icons: wrote ${files.size} files to ${OUT}`);
  }
}

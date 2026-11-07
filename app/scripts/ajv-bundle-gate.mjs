// The ARCH-17 bundle gate: finds unresolved `ajv` import specifiers in built JS, and builds the runtime validator alone the way the app
// build does (Vite production, minified) to count its bytes for the ARCH-18 budget. Session V09 made it (WP2).
// Usage: `node scripts/ajv-bundle-gate.mjs [dist]` checks every .js file under dist (default app/dist) and prints the validator's bytes.
import { readdirSync, readFileSync, statSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { gzipSync } from "node:zlib";

const APP = join(dirname(fileURLToPath(import.meta.url)), "..");

// Module syntax only: an import statement or re-export, a dynamic import, or a require call not inside a string (ajv's runtime helpers
// carry their own source as a string, `require("ajv/dist/runtime/ucs2length").default`, which is data, not an import).
const PATTERNS = [
  /(?:^|[;\s}])(?:import|export)\s*(?:[\w$*{][^;"'`]*?from\s*)?["'`](ajv(?:\/[^"'`]*)?)["'`]/g,
  /\bimport\(\s*["'`](ajv(?:\/[^"'`]*)?)["'`]/g,
  /(?<![`"'\w.$])require\(\s*["'`](ajv(?:\/[^"'`]*)?)["'`]\s*\)/g,
];

/** Every ajv module specifier that built JS still imports. */
export function ajvImports(text) {
  return PATTERNS.flatMap((re) => [...text.matchAll(re)].map((m) => m[1]));
}

function jsFiles(dir) {
  return readdirSync(dir).flatMap((n) => {
    const p = join(dir, n);
    return statSync(p).isDirectory() ? jsFiles(p) : p.endsWith(".js") ? [p] : [];
  });
}

/** Build src/api/validate.ts on its own into outDir; return its files, text and raw and gzip bytes. */
export async function buildValidator(outDir) {
  const { build } = await import("vite");
  await build({
    configFile: false,
    root: APP,
    logLevel: "error",
    mode: "production",
    build: {
      outDir,
      emptyOutDir: true,
      minify: true,
      rollupOptions: { input: join(APP, "src/api/validate.ts"), preserveEntrySignatures: "strict", output: { entryFileNames: "[name].js" } },
    },
  });
  const files = jsFiles(outDir);
  const text = files.map((f) => readFileSync(f, "utf8")).join("\n");
  return { files, text, rawBytes: Buffer.byteLength(text), gzipBytes: files.reduce((n, f) => n + gzipSync(readFileSync(f)).length, 0) };
}

if (process.argv[1] === fileURLToPath(import.meta.url)) {
  const dist = process.argv[2] ?? join(APP, "dist");
  const hits = jsFiles(dist).flatMap((f) => ajvImports(readFileSync(f, "utf8")).map((s) => `${f}: ${s}`));
  if (hits.length) {
    console.error(`ajv-bundle-gate: unresolved ajv import(s):\n${hits.join("\n")}`);
    process.exit(1);
  }
  const { mkdtempSync } = await import("node:fs");
  const { tmpdir } = await import("node:os");
  const v = await buildValidator(mkdtempSync(join(tmpdir(), "b2p-validator-")));
  console.log(`ajv-bundle-gate: ok, ${jsFiles(dist).length} js file(s) in ${dist}; validator alone ${v.rawBytes} bytes raw, ${v.gzipBytes} gzip`);
}

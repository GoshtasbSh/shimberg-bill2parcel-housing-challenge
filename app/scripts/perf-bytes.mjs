// Byte measurement for app/perf-budget.json (RUNBOOK-v3 F1 Bench; ARCH-18 first-route cap): reads a production build directory and
// returns the gzip -9 bytes of the JS and CSS the first route ("/") loads (index.html script, modulepreload and stylesheet links) and
// the shipped font files. Session F1 made it (WP2); src/perf-budget.test.ts and scripts/perf-measure.mjs use it.
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { gzipSync } from "node:zlib";

const gz = (p) => gzipSync(readFileSync(p), { level: 9 }).length;

/** First-route bytes of a built dist directory. */
export function measureDist(dist) {
  const html = readFileSync(join(dist, "index.html"), "utf8");
  // V23 deploy: a `--base /<path>/` build links "/<path>/assets/...", so any same-site path prefix (or "./") before assets/ is allowed.
  const refs = [...html.matchAll(/(?:src|href)="(?:\.\/|(?:\/[^"/:]+)*\/)?(assets\/[^"]+)"/g)].map((m) => m[1]);
  const js = refs.filter((r) => r.endsWith(".js"));
  const css = refs.filter((r) => r.endsWith(".css"));
  const assets = readdirSync(join(dist, "assets"));
  const fonts = assets.filter((f) => /\.(woff2?|ttf)$/.test(f));
  const woff2 = fonts.filter((f) => f.endsWith(".woff2"));
  return {
    firstRouteJs: { files: js, gzipBytes: js.reduce((n, f) => n + gz(join(dist, f)), 0) },
    css: { files: css, gzipBytes: css.reduce((n, f) => n + gz(join(dist, f)), 0) },
    fonts: {
      preloaded: refs.filter((r) => /\.woff2$/.test(r)),
      interWoff2Bytes: woff2.filter((f) => f.startsWith("inter-")).reduce((n, f) => n + statSync(join(dist, "assets", f)).size, 0),
      monoWoff2Bytes: woff2.filter((f) => f.startsWith("jetbrains-")).reduce((n, f) => n + statSync(join(dist, "assets", f)).size, 0),
      files: woff2.length,
    },
  };
}

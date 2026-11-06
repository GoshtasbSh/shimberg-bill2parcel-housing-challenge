// Types for scripts/perf-bytes.mjs (Session F1, WP2), so src/perf-budget.test.ts typechecks.
export type DistBytes = {
  firstRouteJs: { files: string[]; gzipBytes: number };
  css: { files: string[]; gzipBytes: number };
  fonts: { preloaded: string[]; interWoff2Bytes: number; monoWoff2Bytes: number; files: number };
};
export function measureDist(dist: string): DistBytes;

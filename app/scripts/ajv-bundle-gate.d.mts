// Types for ajv-bundle-gate.mjs, so validator-bundle.test.ts can run the bundle gate. Session V09 made it (WP2).
export function ajvImports(text: string): string[];
export function buildValidator(outDir: string): Promise<{ files: string[]; text: string; rawBytes: number; gzipBytes: number }>;

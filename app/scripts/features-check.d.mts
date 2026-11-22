// Types for features-check.mjs, so vite.config.ts and the feature tests can import the registry checks.
// Session F2 made it (WP2).
export type FeatureCheck = { file: string; contains?: string } | { make: string; uses?: string } | { cli: string } | { route: string };
export function makeRecipe(makefile: string, target: string): string | null;
export function cliPaths(repo: string): Set<string>;
export function cliWords(repo: string): Set<string>;
export function routePaths(repo: string): Set<string>;
export function evaluate(check: FeatureCheck, repo: string): boolean;
export function builtMap(features: Record<string, { check: FeatureCheck }>, repo: string): Record<string, boolean>;

// One shared wait for UI tests that render whole pages: findBy and waitFor default to 1 s, which a shared Mac at load 40 or more
// overruns (the workbench run-pages and review-page tests failed at about 1,050 ms). Session V28 made it (flake branch, 2026-11-16).
// A test file calls useLoadedMachineTimeouts() once at module scope; vitest isolates each file, so other files keep their defaults.
import { configure } from "@testing-library/react";
import { vi } from "vitest";

/** The findBy and waitFor timeout that holds on a loaded Mac: a page that renders still settles well inside it. */
export const LOADED_FIND_MS = 10_000;
/** The per-test timeout for files that use LOADED_FIND_MS: a few sequential waits must fit in one test. */
export const LOADED_TEST_MS = 30_000;

export function useLoadedMachineTimeouts(): void {
  configure({ asyncUtilTimeout: LOADED_FIND_MS });
  vi.setConfig({ testTimeout: LOADED_TEST_MS });
}

// Vitest setup: registers jest-dom matchers and unmounts rendered trees after each test.
// Session 00 made it; V30 set the async query wait (lead decision 2026-11-16).
import "@testing-library/jest-dom/vitest";
import { cleanup, configure } from "@testing-library/react";
import { afterEach } from "vitest";

// findBy/waitFor wait 5 s, not 1 s: on the shared Mac under load the first render passed 1 s and flaked full runs; a miss still fails (test-setup.test.tsx).
configure({ asyncUtilTimeout: 5000 });

afterEach(() => {
  cleanup();
});

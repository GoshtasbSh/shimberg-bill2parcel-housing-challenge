// Vitest setup: registers jest-dom matchers and unmounts rendered trees after each test.
// Session 00 made it.
import "@testing-library/jest-dom/vitest";
import { cleanup } from "@testing-library/react";
import { afterEach } from "vitest";

afterEach(() => {
  cleanup();
});

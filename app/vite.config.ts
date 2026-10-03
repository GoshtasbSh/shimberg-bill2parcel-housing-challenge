// Vite build config for the app plus the Vitest unit test settings.
// Session 00 made it; unit tests run in jsdom with jest-dom matchers, and e2e/ is left to Playwright.
import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test-setup.ts"],
    include: ["src/**/*.test.{ts,tsx}"],
  },
});

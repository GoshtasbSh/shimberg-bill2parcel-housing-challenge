// The only map from a Figma font family (type.json, strings/) to the @font-face family the app registers, for the FIGMA PIXEL GATE type check (RUNBOOK-v3 section 5.0 check 4).
// platformName is the familyName CDP CSS.getPlatformFontsForNode reports for the packaged file; opsz is the axis range read from the packaged woff2 (null when the font has no opsz axis).
// figmaOpsz is the optical size Figma draws the family at, when fixed (Inter: 14 at every size).
// Session F1 made it (WP1); src/kit/fonts.test.ts checks cssFamily against the installed package CSS and opsz against the woff2, and the WP3 Playwright test re-measures platformName on every run.
// Team lead decision D1 (2026-11-02): Inter ships as the wght-only file (no opsz axis), so opsz is null and the Figma opsz is recorded as fixed at 14.
export type FigmaFont = {
  /** font-family declared by the package's @font-face rules; first entry of --font-sans / --font-mono. */
  cssFamily: string;
  /** familyName from CSS.getPlatformFontsForNode per weight used in type.json, measured once on the packaged files
      (2026-11-02, Playwright 1.63.0 Chromium, cloud machine). The static JetBrains Mono 500 file names itself "JetBrains Mono Medium". */
  platformName: Readonly<Record<number, string>>;
  /** opsz axis of the packaged woff2, used to clamp the Figma opsz under font-optical-sizing:auto. */
  opsz: { min: number; max: number } | null;
  /** The opsz Figma draws this family at, fixed for every size (decision D1); absent when Figma records none. */
  figmaOpsz?: number;
};

export const FIGMA_FONTS = {
  Inter: { cssFamily: "Inter Variable", platformName: { 400: "Inter", 500: "Inter", 600: "Inter", 700: "Inter" }, opsz: null, figmaOpsz: 14 },
  "JetBrains Mono": { cssFamily: "JetBrains Mono", platformName: { 400: "JetBrains Mono", 500: "JetBrains Mono Medium" }, opsz: null },
} as const satisfies Record<string, FigmaFont>;

export type FigmaFamily = keyof typeof FIGMA_FONTS;

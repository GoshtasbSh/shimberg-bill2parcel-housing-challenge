// The shipped copy of the public shell: top bar, phone top bar and bottom nav labels, plus their accessible names. Session F2 made it
// (WP1). Static UI copy from the D1 and M1 frames only; it is in the first-route chunk, so it holds no vocabulary label and no data.

export const SHELL = {
  brand: "Bill2Parcel",
  nav: { questions: "Questions", results: "Florida results", rules: "Rules from the bill", how: "How it works", reproduce: "Reproduce" },
  phoneNav: { questions: "Questions", results: "Results", rules: "Rules", more: "More" },
  search: "Find a place",
  searchKey: "⌘K",
  searchLabel: "Find a place (county or district)",
  billPicker: "Bill and run",
  themeLabel: "Toggle light and dark theme",
  mainNav: "Main",
  phoneNavLabel: "Sections",
  // Session F2r (WP-B): the phone top bar's section menu button (hidden until keyboard focus; WCAG 1.4.10 at 320 px).
  menuLabel: "Menu",
} as const;


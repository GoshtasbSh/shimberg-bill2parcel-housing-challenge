// The Question part of document.title (ARCH-18, 06-DESIGN D-3.3) on routes whose name is not a shell nav label (shell.ts).
// Session V28 made it (BN-1). Static UI copy only, listed in the V28 report's TEAM LEAD REVIEW table; it is imported by the lazy
// RouteTitle chunk, never by the first route.
export const TITLES = { why: "Why this result", compare: "Compare runs", note: "Policy note", utah: "Utah capacity", workbench: "Workbench" } as const;

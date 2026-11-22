// Public route group "results": an empty list at F1 that public.tsx concatenates; F3 fills it (D2 to D3, D9, M2 to M5).
// Session F1 made it (WP3), so parallel sessions add routes in their own file and never edit the same lines. Session F3 (WP1) added
// "/fl/:bill/:run" (D2, D2b, D2c, D2-loading, D2-zoom200; M2, M3, M9, M10, M16) as its own lazy chunk, so nothing new reaches the
// first route "/" (ARCH-18). WP2 (D3, M4, M5: ?geo=) and WP3 (D9: /fl/:bill/:run/why) add their routes here.
// Paths stay string literals: app/e2e/static-routes.ts parses them for the Playwright route checks.
import { lazy, Suspense } from "react";
import type { AppRoute } from "../types";

const Results = lazy(() => import("../../pages/results/Results"));
// WP3 (Session F3): the D9 "why this result" page is its own lazy chunk (no map, no county outlines).
const Why = lazy(() => import("../../pages/results/Why"));
// The county outlines (V06 cb_2025 display build, about 16 KB gz) load only when a map view renders. Every dynamic import of the
// results pages starts here, in the route file: one inside a lazy chunk makes rolldown split React out of the first route (mapSlot.tsx).
const CountyMap = lazy(() => import("../../pages/results/CountyMap"));

/** While the page chunk loads: busy, with no text and no number. */
function Loading(): React.JSX.Element {
  return <div aria-busy="true" style={{ minHeight: "100vh", background: "var(--bg-canvas)" }} />;
}

export const resultsRoutes: AppRoute[] = [
  {
    path: "/fl/:bill/:run",
    element: (
      <Suspense fallback={<Loading />}>
        <Results CountyMap={CountyMap} />
      </Suspense>
    ),
  },
  {
    path: "/fl/:bill/:run/why",
    element: (
      <Suspense fallback={<Loading />}>
        <Why />
      </Suspense>
    ),
  },
];

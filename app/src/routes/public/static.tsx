// Public route group "static": the public pages F2 builds (D1 and M1 at "/", D6, D7/M12 and D10/M15), concatenated by public.tsx.
// Session F1 made it (WP3), so parallel sessions add routes in their own file and never edit the same lines. Session F2 (WP1) added "/",
// Session F2 (WP2) added "/how-it-works", "/fl/:bill/:run/reproduce" and "/ut/:bill/:run" (routes.json; data routes take ?run_hash=).
// Paths stay string literals: app/e2e/static-routes.ts parses them for the Playwright route checks. "/" is the first route, so it is
// the only eager page; every later page here is its own lazy chunk (ARCH-18 first-route budget).
import { lazy, Suspense } from "react";
import HomeRoute from "../../pages/home/Home";
import type { AppRoute } from "../types";

const HowItWorks = lazy(() => import("../../pages/public/HowItWorks"));
const Reproduce = lazy(() => import("../../pages/public/Reproduce"));
const Utah = lazy(() => import("../../pages/public/Utah"));

/** While a page chunk loads: busy, with no text and no number. */
function Loading(): React.JSX.Element {
  return <div aria-busy="true" style={{ minHeight: "100vh", background: "var(--bg-canvas)" }} />;
}
const page = (Page: React.ComponentType) => (
  <Suspense fallback={<Loading />}>
    <Page />
  </Suspense>
);

export const staticRoutes: AppRoute[] = [
  { path: "/", element: <HomeRoute /> },
  { path: "/how-it-works", element: page(HowItWorks) },
  { path: "/fl/:bill/:run/reproduce", element: page(Reproduce) },
  { path: "/ut/:bill/:run", element: page(Utah) },
];

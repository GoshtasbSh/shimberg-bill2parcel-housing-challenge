// Root component of the Bill2Parcel app: the route registries (the public home page "/" is in app/src/routes/public/static.tsx) and
// the kit gallery at /gallery.
// Session 09; the router itself is provided by main.tsx so tests can use a memory router.
// Session F1 added the public and workbench route registries (app/src/routes/), so later sessions add routes without editing this file.
// Session F1 (WP2, ARCH-18 perf): /gallery and the figma Spec state load lazily, so the first route ("/") ships only what it renders.
// Session F2 (WP1) removed the placeholder Home: "/" is the D1/M1 home page from the static route group.
// Session V28 (BN-3): the registered routes come from routes/app.ts, which drops the workbench in the static judged build.
// Session V28 (BN-1, ARCH-18): RouteTitle sets document.title "Question · County · Bill" on every route change.
// Session V31-skip: the skip link (kit/SkipLink.tsx) renders before the routes, so it is the first focusable on every route.
// Session F7 (F7-9): the catch-all "*" route shows data/NotFound (its own lazy chunk) for any path no registry holds, never a blank body.
import { lazy, Suspense } from "react";
import { Route, Routes } from "react-router";
import { figmaState } from "./figma/state";
import { SkipLink } from "./kit/SkipLink";
import { appRoutes } from "./routes/app";

const Gallery = lazy(() => import("./gallery/Gallery"));
// Session V28 (BN-1): its own chunk, so the first route stays inside the ARCH-18 byte cap; the title lands once the chunk loads.
const RouteTitle = lazy(() => import("./data/routeTitle"));
const SpecFocusStates = lazy(() => import("./figma/SpecFocusStates"));
const NotFound = lazy(() => import("./data/NotFound"));

function Loading(): React.JSX.Element {
  return <main aria-busy="true" style={{ padding: 24 }} />;
}

export default function App(): React.JSX.Element {
  return (
    <>
      <SkipLink />
      <Suspense fallback={null}>
        <RouteTitle />
      </Suspense>
      <Routes>
        <Route
          path="/gallery"
          element={<Suspense fallback={<Loading />}>{import.meta.env.MODE === "figma" && figmaState() === "focus-all" ? <SpecFocusStates /> : <Gallery />}</Suspense>}
        />
        {appRoutes.map((r) => (
          <Route key={r.path} path={r.path} element={r.element} />
        ))}
        <Route
          path="*"
          element={
            <Suspense fallback={<Loading />}>
              <NotFound />
            </Suspense>
          }
        />
      </Routes>
    </>
  );
}

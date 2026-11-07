// Root component of the Bill2Parcel workbench: the home placeholder at / and the kit gallery at /gallery.
// Session 09; the router itself is provided by main.tsx so tests can use a memory router.
// Session F1 added the public and workbench route registries (app/src/routes/), so later sessions add routes without editing this file.
// Session F1 (WP2, ARCH-18 perf): /gallery and the figma Spec state load lazily, so the first route ("/") ships only what it renders.
import { lazy, Suspense } from "react";
import { Link, Route, Routes } from "react-router";
import { figmaState } from "./figma/state";
import { publicRoutes } from "./routes/public";
import { workbenchRoutes } from "./routes/workbench";

const Gallery = lazy(() => import("./gallery/Gallery"));
const SpecFocusStates = lazy(() => import("./figma/SpecFocusStates"));

function Loading(): React.JSX.Element {
  return <main aria-busy="true" style={{ padding: 24 }} />;
}

function Home(): React.JSX.Element {
  return (
    <main style={{ padding: 24 }}>
      <h1>Bill2Parcel</h1>
      <p>Workbench under construction</p>
      <p>
        <Link to="/gallery">Open the component gallery</Link>
      </p>
    </main>
  );
}

export default function App(): React.JSX.Element {
  return (
    <Routes>
      <Route path="/" element={<Home />} />
      <Route
        path="/gallery"
        element={<Suspense fallback={<Loading />}>{import.meta.env.MODE === "figma" && figmaState() === "focus-all" ? <SpecFocusStates /> : <Gallery />}</Suspense>}
      />
      {[...publicRoutes, ...workbenchRoutes].map((r) => (
        <Route key={r.path} path={r.path} element={r.element} />
      ))}
    </Routes>
  );
}

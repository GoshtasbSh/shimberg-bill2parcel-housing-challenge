// The workbench route registry, empty at F1; F5 and V28b add the /workbench routes here.
// Session F1 made it (WP3) so the public and workbench sessions never edit the same file.
// Session F5 (WP1) added /workbench (entry), /workbench/projects/:id (W1), /draft (W2, W2b) and /review (M8); every page is a React.lazy
// chunk, so the public first route "/" ships none of the workbench code or CSS. WP3 added /check (W5) and /runs/:run (W6 static).
// Session V28b (WP1) added /workbench/settings (W8, global) and (WP3) /parcels (W7).
import { lazy, Suspense, type ComponentType } from "react";
import type { AppRoute } from "./types";

function Loading(): React.JSX.Element {
  // The page chunk is still loading, so the shell (a lazy chunk too) cannot draw yet; each page draws the shell itself once it arrives.
  return <main aria-busy="true" style={{ padding: 24 }}><p role="status">Loading the workbench…</p></main>;
}

// V28b: one lazy page per route in one helper, so each workbench route costs the first route only its path and import (bytes).
const page = (load: () => Promise<{ default: ComponentType }>): React.ReactNode => {
  const Page = lazy(load);
  return (
    <Suspense fallback={<Loading />}>
      <Page />
    </Suspense>
  );
};
const P = "/workbench/projects/:id";

export const workbenchRoutes: AppRoute[] = [
  { path: "/workbench", element: page(() => import("../workbench/Entry")) },
  { path: "/workbench/settings", element: page(() => import("../workbench/SettingsPage")) },
  { path: P, element: page(() => import("../workbench/ProjectPage")) },
  { path: `${P}/draft`, element: page(() => import("../workbench/DraftPage")) },
  { path: `${P}/review`, element: page(() => import("../workbench/ReviewPage")) },
  { path: `${P}/check`, element: page(() => import("../workbench/CheckPage")) },
  { path: `${P}/runs/:run`, element: page(() => import("../workbench/ResultsPage")) },
  { path: `${P}/parcels`, element: page(() => import("../workbench/ParcelPage")) },
  { path: `${P}/data`, element: page(() => import("../workbench/DataPage")) }, // V28b WP2a (W4, layers only until V25b)
];

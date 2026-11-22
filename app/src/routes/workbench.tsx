// The workbench route registry, empty at F1; F5 and V28b add the /workbench routes here.
// Session F1 made it (WP3) so the public and workbench sessions never edit the same file.
// Session F5 (WP1) added /workbench (entry), /workbench/projects/:id (W1), /draft (W2, W2b) and /review (M8); every page is a React.lazy
// chunk, so the public first route "/" ships none of the workbench code or CSS. WP3 added /check (W5) and /runs/:run (W6 static).
import { lazy, Suspense } from "react";
import type { AppRoute } from "./types";

const Entry = lazy(() => import("../workbench/Entry"));
const ProjectPage = lazy(() => import("../workbench/ProjectPage"));
const DraftPage = lazy(() => import("../workbench/DraftPage"));
const ReviewPage = lazy(() => import("../workbench/ReviewPage"));
const CheckPage = lazy(() => import("../workbench/CheckPage"));
const ResultsPage = lazy(() => import("../workbench/ResultsPage"));

function Loading(): React.JSX.Element {
  return <main aria-busy="true" style={{ padding: 24 }} />;
}
const wrap = (el: React.ReactNode) => <Suspense fallback={<Loading />}>{el}</Suspense>;

export const workbenchRoutes: AppRoute[] = [
  { path: "/workbench", element: wrap(<Entry />) },
  { path: "/workbench/projects/:id", element: wrap(<ProjectPage />) },
  { path: "/workbench/projects/:id/draft", element: wrap(<DraftPage />) },
  { path: "/workbench/projects/:id/review", element: wrap(<ReviewPage />) },
  { path: "/workbench/projects/:id/check", element: wrap(<CheckPage />) },
  { path: "/workbench/projects/:id/runs/:run", element: wrap(<ResultsPage />) },
];

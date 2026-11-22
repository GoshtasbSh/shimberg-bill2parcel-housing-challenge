// Session F4. Public run comparison routes, loaded only when visited.
import { lazy, Suspense } from "react";
import type { AppRoute } from "../types";

const Compare = lazy(() => import("../../pages/compare/Compare"));
const Rules = lazy(() => import("../../pages/compare/Rules"));
const Note = lazy(() => import("../../pages/compare/Note"));

export const compareRoutes: AppRoute[] = [
  {
    path: "/fl/:bill/:run/compare",
    element: <Suspense fallback={<div aria-busy="true" />}><Compare /></Suspense>,
  },
  {
    path: "/fl/:bill/:run/rules",
    element: <Suspense fallback={<div aria-busy="true" />}><Rules /></Suspense>,
  },
  {
    path: "/fl/:bill/:run/note",
    element: <Suspense fallback={<div aria-busy="true" />}><Note /></Suspense>,
  },
];

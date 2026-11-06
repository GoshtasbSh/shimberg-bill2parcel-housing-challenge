// The public site route registry: the static, results and compare groups in that order. App.tsx composes it with the workbench registry.
// Session F1 made it (WP3); only F1 and F2 touch this file, F3 and F4 add routes in their own group file.
import { compareRoutes } from "./public/compare";
import { resultsRoutes } from "./public/results";
import { staticRoutes } from "./public/static";
import type { AppRoute } from "./types";

export const publicRoutes: AppRoute[] = [...staticRoutes, ...resultsRoutes, ...compareRoutes];

// The routes this build registers: every public route, plus the workbench routes except in the judged static build
// (`vite build --mode static`, ARCH-18 and D-4.12), where the ternary folds at build time and the workbench registry is dropped.
// Session V28 made it (BN-3); App.tsx and the home link rule (pages/home/links.ts) both read it.
import { publicRoutes } from "./public";
import type { AppRoute } from "./types";
import { workbenchRoutes } from "./workbench";

export const STATIC_BUILD = import.meta.env.MODE === "static";
export const appRoutes: AppRoute[] = STATIC_BUILD ? publicRoutes : [...publicRoutes, ...workbenchRoutes];

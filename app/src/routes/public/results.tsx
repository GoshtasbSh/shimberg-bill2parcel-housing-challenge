// Public route group "results": an empty list at F1 that public.tsx concatenates; F3 fills it (D2 to D3, D9, M2 to M5).
// Session F1 made it (WP3), so parallel sessions add routes in their own file and never edit the same lines.
import type { AppRoute } from "../types";

export const resultsRoutes: AppRoute[] = [];

// Public route group "static": an empty list at F1 that public.tsx concatenates; F2 fills it (D1, D6, D7, D10).
// Session F1 made it (WP3), so parallel sessions add routes in their own file and never edit the same lines.
import type { AppRoute } from "../types";

export const staticRoutes: AppRoute[] = [];

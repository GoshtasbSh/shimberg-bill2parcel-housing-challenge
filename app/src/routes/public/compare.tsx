// Public route group "compare": an empty list at F1 that public.tsx concatenates; F4 fills it (D4, D5, D8, M6, M7).
// Session F1 made it (WP3), so parallel sessions add routes in their own file and never edit the same lines.
import type { AppRoute } from "../types";

export const compareRoutes: AppRoute[] = [];

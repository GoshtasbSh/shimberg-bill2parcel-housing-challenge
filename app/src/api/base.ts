// The one API base: VITE_API_BASE when a build sets it, else "/api", which vite dev and preview proxy to the API on 127.0.0.1:8000.
// Session F1 made it (WP3, App-to-API wiring); only app/src/api/* may read it (tested), and the figma mode never calls it.
export const API_BASE: string = import.meta.env.VITE_API_BASE ?? "/api";

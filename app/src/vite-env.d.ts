// Vite client types (import.meta.env, import.meta.glob) plus the one app env variable, VITE_API_BASE.
// Session F1 made it (WP3).
/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_BASE?: string;
}

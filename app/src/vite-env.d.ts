// Vite client types (import.meta.env, import.meta.glob) plus the one app env variable, VITE_API_BASE.
// Session F1 made it (WP3). Session V28 (BN-3) added __B2P_FEATURE_SESSIONS__, the build-time session of each features.ts id.
/// <reference types="vite/client" />

interface ImportMetaEnv {
  readonly VITE_API_BASE?: string;
}

/** The session that builds each features.ts id (vite.config.ts define), read by the NOT DONE list in place of the registry. */
declare const __B2P_FEATURE_SESSIONS__: Readonly<Record<string, string>>;

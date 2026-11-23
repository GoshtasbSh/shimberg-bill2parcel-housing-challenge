// The e2e ports, one place: each worktree may set its own so two sessions never share a server, and every Playwright config starts
// its servers fresh (reuseExistingServer false), so a busy port fails loudly instead of testing another worktree's build. Session V28
// made it (fix branch, 2026-11-16). B2P_E2E_PORT (preview, 4391), B2P_E2E_API_PORT (API, 8000), B2P_E2E_API2_PORT (W2b API, 8001),
// B2P_E2E_FIGMA_PORT (figma and study preview, 4393), B2P_E2E_STATIC_PORT (judged static site preview, 4397; Session V27), B2P_E2E_LOGIN_PORT and B2P_E2E_LOGIN_API_PORT (login preview
// 4399 and its credentialed API 8002; Session V23); unset means today's port.
function port(name: string, fallback: number): number {
  const raw = process.env[name];
  if (raw === undefined || raw === "") return fallback;
  if (!/^\d{2,5}$/.test(raw) || Number(raw) > 65535) throw new Error(`${name} must be a port number, got "${raw}"`);
  return Number(raw);
}

export const ports = () => ({
  preview: port("B2P_E2E_PORT", 4391),
  api: port("B2P_E2E_API_PORT", 8000),
  api2: port("B2P_E2E_API2_PORT", 8001),
  figma: port("B2P_E2E_FIGMA_PORT", 4393),
  static: port("B2P_E2E_STATIC_PORT", 4397),
  login: port("B2P_E2E_LOGIN_PORT", 4399),
  loginApi: port("B2P_E2E_LOGIN_API_PORT", 8002),
});

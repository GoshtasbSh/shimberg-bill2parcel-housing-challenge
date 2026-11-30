// The A1-2 storage gate for W8 Settings on the production build, with a mocked API (page.route, synthetic bodies): after a key is entered,
// localStorage, sessionStorage, cookies, IndexedDB, Cache Storage, service workers and the URL hold none of it; a reload forgets it; the
// key leaves the page only once, in the X-B2P-LLM-Key header of POST /compile to the local API, and no request goes to any other origin.
// Session V28b made it (WP1); the key is a fake canary and the compile is answered by the mock, so no model host is ever called.
import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page, type Request, type Route } from "@playwright/test";
import { AXE_TAGS } from "./a11y-checks";

const CANARY = `v28b-canary-${crypto.randomUUID()}`; // a fresh fake key per run, never a real one
const H = "1".repeat(64);
const project = { id: "syn1", title: "Synthetic project", created_at: "2000-01-01T00:00:00Z", label: "synthetic", archived_run_ids: [], bill: { stored_name: "b.txt", original_name: "pasted text", kind: "text", url: null, bytes: 1, sha256: H, uploaded_at: "2000-01-02T00:00:00Z", metadata: { bill_number: "SB 0", status: "filed" }, warnings: [] }, draft: null, published_run_id: null, rules_versions: [], settings: { summary_enabled: true } };
const providers = {
  hosts: [
    { id: "navigator", label: "UF NaviGator (default)", host: "nav.example.test", base_url: "https://nav.example.test/v1", adapter: "openai_chat" },
    { id: "anthropic", label: "Anthropic Claude", host: "claude.example.test", base_url: "https://claude.example.test/v1", adapter: "anthropic_messages" },
  ],
  local_mode: false,
  default: { kind: "navigator", host: "nav.example.test", model: "synthetic-model", server_key: true },
  scores: [],
};
const API: Record<string, unknown> = {
  "GET /api/llm/providers": providers,
  "GET /api/llm/models": { host: "claude.example.test", models: [{ id: "synthetic-claude-model", score: null }] },
  "GET /api/projects": [],
  "GET /api/projects/syn1": project,
  "GET /api/projects/syn1/rules": [],
  "GET /api/projects/syn1/runs": [],
  "GET /api/jobs": [],
  "GET /api/layers": [],
  "POST /api/projects/syn1/compile": { id: "j1", kind: "compile", project_id: "syn1", state: "queued", submitted_at: "2000-01-01T00:00:00Z", started_at: null, steps: [] },
  "GET /api/jobs/j1": { id: "j1", kind: "compile", project_id: "syn1", state: "queued", submitted_at: "2000-01-01T00:00:00Z", started_at: null, steps: [] },
};

async function mockApi(page: Page): Promise<void> {
  await page.route("**/api/**", async (route: Route) => {
    const req = route.request();
    const key = `${req.method()} ${new URL(req.url()).pathname}`;
    if (key in API) return route.fulfill({ status: req.method() === "POST" ? 202 : 200, json: API[key] });
    return route.fulfill({ status: 404, json: { code: "not_found", reason: "There is nothing at this address.", items: [] } });
  });
}

/** Every browser-side store a page can write, read back as one string. */
async function stores(page: Page): Promise<string> {
  return page.evaluate(async () => {
    const out: string[] = [location.href, document.cookie];
    for (const s of [localStorage, sessionStorage]) for (let i = 0; i < s.length; i++) out.push(`${s.key(i)}=${s.getItem(s.key(i) ?? "")}`);
    const dbs = (await indexedDB.databases?.()) ?? [];
    out.push(`idb:${dbs.map((d) => d.name).join(",")}`);
    if ("caches" in self) out.push(`caches:${(await caches.keys()).join(",")}`);
    const sw = navigator.serviceWorker ? await navigator.serviceWorker.getRegistrations() : [];
    out.push(`sw:${sw.length}`);
    return out.join("\n");
  });
}

test.describe("W8 Settings: the key stays in page memory", () => {
  test("nothing stores the key, only POST /compile carries it, and a reload forgets it", async ({ page, baseURL, viewport }) => {
    test.skip((viewport?.width ?? 0) < 900, "the sidebar links the draft page at desktop width");
    await mockApi(page);
    await page.addInitScript(() => localStorage.setItem("b2p.workbench.lastProject", "syn1"));
    const requests: Request[] = [];
    page.on("request", (r) => requests.push(r));
    await page.goto("/workbench/settings");
    await expect(page.getByRole("heading", { level: 1, name: "AI provider" })).toBeVisible();

    // Team lead 2026-11-29: one key per host, checked at once; reader 1 then picks that host and one of its live models.
    const card = page.getByRole("listitem", { name: /^Anthropic Claude/ });
    const box = card.getByLabel("Your Anthropic Claude API key");
    await expect(box).toHaveAttribute("type", "password");
    await box.fill(CANARY);
    await card.getByRole("button", { name: "Check key" }).click();
    await expect(page.getByRole("listitem", { name: "Anthropic Claude: Connected · 1 models" })).toBeVisible();
    await expect(box).toHaveValue("");
    await expect(card.getByText(`Your key ending …${CANARY.slice(-4)}, held in this tab only.`)).toBeVisible();
    await page.getByRole("group", { name: "Reader 1" }).getByLabel("AI host").selectOption("anthropic");
    await expect(page.getByRole("group", { name: "Reader 1" }).getByLabel("Model")).toHaveValue("synthetic-claude-model");
    expect(await page.content()).not.toContain(CANARY);
    const after = await stores(page);
    expect(after).not.toContain(CANARY);
    expect(after).toContain("sw:0");

    // In-app navigation keeps the page (and the key); the compile request carries it once, to the local API.
    // Team lead 2026-11-29: a dialog names the three readers first; the draft starts from it.
    await page.getByRole("link", { name: "Draft rules (AI)" }).click();
    await page.getByRole("button", { name: "Draft rules with AI" }).click();
    await page.getByRole("dialog", { name: "Three AI readers will read this bill" }).getByRole("button", { name: "Start the draft" }).click();
    await expect.poll(() => requests.some((r) => r.method() === "POST")).toBe(true);
    // The key rides only in the X-B2P-LLM-Key header: once on the compile, and on the key check (the host's live model list).
    const carried = requests.filter((r) => Object.values(r.headers()).includes(CANARY));
    const where = carried.map((r) => `${r.method()} ${new URL(r.url()).pathname}`);
    expect(where.filter((w) => w === "POST /api/projects/syn1/compile")).toHaveLength(1);
    expect(where.filter((w) => w !== "POST /api/projects/syn1/compile" && w !== "GET /api/llm/models")).toEqual([]);
    for (const r of carried) {
      expect(r.headers()["x-b2p-llm-key"]).toBe(CANARY);
      expect(r.postData() ?? "").not.toContain(CANARY);
    }
    const origin = new URL(baseURL ?? page.url()).origin;
    expect(requests.map((r) => new URL(r.url()).origin).filter((o) => o !== origin)).toEqual([]);
    for (const r of requests) expect(r.url()).not.toContain(CANARY);
    expect(await stores(page)).not.toContain(CANARY);

    // A reload starts with no key: the page shows none held and the pill says so.
    await page.goto("/workbench/settings");
    await expect(page.getByRole("heading", { level: 1, name: "AI provider" })).toBeVisible();
    await expect(page.getByText(/Your key ending/)).toHaveCount(0);
    await expect(page.getByRole("link", { name: /AI: server default\s*no key in this tab/ })).toBeVisible();
  });

  for (const scheme of ["light", "dark"] as const) {
    test(`axe finds no violation on /workbench/settings (${scheme})`, async ({ page }) => {
      await mockApi(page);
      await page.emulateMedia({ colorScheme: scheme });
      await page.goto("/workbench/settings");
      await expect(page.getByRole("heading", { level: 1, name: "AI provider" })).toBeVisible();
      const res = await new AxeBuilder({ page }).withTags([...AXE_TAGS]).analyze();
      expect(res.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`)).toEqual([]);
    });
  }
});

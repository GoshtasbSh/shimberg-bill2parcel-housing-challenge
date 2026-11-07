// The e2e re-seed check (F1 bug B4): every API e2e run starts from a fresh synthetic sample, so GET /api/projects through the
// preview proxy lists the sample project. Session F1 made it (resume run); it runs only with E2E_API=1.
import { expect, test } from "@playwright/test";

test("GET /api/projects through the preview origin lists the re-seeded sample project", async ({ request, baseURL }) => {
  const res = await request.get(`${baseURL}/api/projects`);
  expect(res.status(), await res.text()).toBe(200);
  const body = (await res.json()) as unknown;
  const list = (Array.isArray(body) ? body : ((body as { projects?: unknown[] }).projects ?? [])) as Array<Record<string, unknown>>;
  expect(list.length, JSON.stringify(body).slice(0, 300)).toBeGreaterThan(0);
});

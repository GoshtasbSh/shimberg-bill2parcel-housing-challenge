// Tests for the W3 review logic (app/src/workbench/review.ts) and the review writes of app/src/api/workbench.ts: every write body the
// workbench sends is checked against the OpenAPI request schema of its endpoint with every object closed (the s08-api models forbid
// extra fields), plus the reviewer rule, the proposed commit version and the no-bulk grep. Session F5 made them (WP2).
import { mkdirSync, mkdtempSync, readdirSync, readFileSync, rmSync, statSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { afterAll, describe, expect, it } from "vitest";
import { ApiError, workbenchApi, type Transport, type WbRequest } from "../api/workbench";
import { requestErrors } from "./openapiCheck";
import { approveBody, commitBody, editBody, fieldErrors, nextMinor, parseValue, pendingRuleIds, REJECT_REASONS, rejectBody, rejectReason, reviewerOk } from "./review";

const SRC = join(__dirname, "..");

function recorder(): { api: ReturnType<typeof workbenchApi>; calls: WbRequest[] } {
  const calls: WbRequest[] = [];
  const t: Transport = { now: () => 0, send: async (req) => (calls.push(req), { status: 200, body: {} }) };
  return { api: workbenchApi(t), calls };
}
const H = "a".repeat(64);

describe("review writes (PATCH /draft/rules/{rule_id}, POST /rules/commit)", () => {
  it("send exactly the s08-api bodies, with x-b2p-client on the wire and the rule id in the path", async () => {
    const { api, calls } = recorder();
    await api.patchRule("p 1", "R-15", approveBody(H, "Ana"));
    await api.patchRule("p1", "R-06", editBody(H, "Ana", "3", "stories"));
    await api.patchRule("p1", "R-22", rejectBody(H, "Ana", "Wrong value"));
    await api.commitRules("p1", commitBody("1.3.0", "A note", "Ana", H));
    expect(calls.map((c) => `${c.method} ${c.path}`)).toEqual([
      "PATCH /api/projects/p%201/draft/rules/R-15",
      "PATCH /api/projects/p1/draft/rules/R-06",
      "PATCH /api/projects/p1/draft/rules/R-22",
      "POST /api/projects/p1/rules/commit",
    ]);
    expect(calls.map((c) => c.body)).toEqual([
      { action: "approve", base_hash: H, reviewer: "Ana" },
      { action: "edit", base_hash: H, reviewer: "Ana", value: 3, unit: "stories" },
      { action: "reject", base_hash: H, reviewer: "Ana", reason: "Wrong value" },
      { version: "1.3.0", note: "A note", reviewer: "Ana", base_hash: H, approve_pending: false },
    ]);
  });

  it("every workbench write body matches its OpenAPI request schema with objects closed (PATCH, commit, projects, bill, compile)", async () => {
    const { api, calls } = recorder();
    await api.patchRule("p1", "R-1", approveBody(H, "Ana"));
    await api.patchRule("p1", "R-1", editBody(H, "Ana", "lookup table", null));
    await api.patchRule("p1", "R-1", editBody(H, "Ana", "", "none"));
    await api.patchRule("p1", "R-1", rejectBody(H, "Ana", "Other text"));
    await api.commitRules("p1", commitBody("1.0.0", "n", "Ana", H));
    await api.createProject("A title");
    await api.billText("p1", "text");
    await api.billUrl("p1", "https://www.flsenate.gov/x");
    await api.compile("p1");
    await api.cancelJob("j1");
    expect(calls).toHaveLength(10);
    expect(calls.flatMap(requestErrors)).toEqual([]);
  });

  it("the closed request schema refuses an extra field (the API answers such a body with 422)", () => {
    const bad = { method: "PATCH", path: "", template: "/api/projects/{project_id}/draft/rules/{rule_id}", body: { ...editBody(H, "Ana", "3", "stories"), lookup_table: "any-table" } } as WbRequest;
    expect(requestErrors(bad).join("\n")).toMatch(/additional properties/);
    const commit = { method: "POST", path: "", template: "/api/projects/{project_id}/rules/commit", body: { ...commitBody("1.0.0", "n", "A", H), reason: "x" } } as WbRequest;
    expect(requestErrors(commit).join("\n")).toMatch(/additional properties/);
  });
});

describe("review logic", () => {
  it("reviewerOk follows the API _plain rule: 1 to 80 characters after strip, no control characters, nothing stricter", () => {
    expect(reviewerOk("")).toBe(false);
    expect(reviewerOk("   ")).toBe(false);
    expect(reviewerOk("a")).toBe(true);
    expect(reviewerOk(" Ana Díaz ")).toBe(true);
    expect(reviewerOk("x".repeat(80))).toBe(true);
    expect(reviewerOk(`  ${"x".repeat(80)}  `)).toBe(true);
    expect(reviewerOk("x".repeat(81))).toBe(false);
    expect(reviewerOk("a\u0007b")).toBe(false);
    expect(reviewerOk("O'Brien <reviewer@uf>")).toBe(true);
  });
  it("proposes the next minor of the highest committed version, 1.0.0 when none", () => {
    expect(nextMinor([])).toBe("1.0.0");
    expect(nextMinor([{ version: "1.2.0" }])).toBe("1.3.0");
    expect(nextMinor([{ version: "1.10.4" }, { version: "1.9.0" }, { version: "0.3.1" }])).toBe("1.11.0");
    expect(nextMinor([{ version: "2.0.0" }, { version: "10.1.0" }])).toBe("10.2.0");
  });
  it("parses an edited value as the API's value type: number, boolean, null or text", () => {
    expect(parseValue("3")).toBe(3);
    expect(parseValue("-0.5")).toBe(-0.5);
    expect(parseValue("true")).toBe(true);
    expect(parseValue("false")).toBe(false);
    expect(parseValue("")).toBeNull();
    expect(parseValue("3 stories")).toBe("3 stories");
    expect(parseValue("1e999")).toBe("1e999");
  });
  it("sends the chosen reject label, or the note for Other; nothing without a reason", () => {
    expect(REJECT_REASONS).toEqual(["Not in the bill (quote not found)", "Wrong value", "Wrong scope", "Duplicate of another rule", "Other (write a note)"]);
    expect(rejectReason(null, "")).toBeNull();
    expect(rejectReason("Wrong scope", "ignored")).toBe("Wrong scope");
    expect(rejectReason("Other (write a note)", "  ")).toBeNull();
    expect(rejectReason("Other (write a note)", "The clause was repealed.")).toBe("The clause was repealed.");
    expect(rejectReason("Other (write a note)", "x".repeat(501))).toBeNull();
  });
  it("maps a 422's body.<field> items to that field and keeps the rest general", () => {
    const e = new ApiError(422, { code: "bad_request", reason: "The request is not valid.", items: ["body.note: Value error, must be 1 to 500 characters", "body.reviewer: Value error, may not hold control characters", "something else"] });
    expect(fieldErrors(e)).toEqual({ note: ["Value error, must be 1 to 500 characters"], reviewer: ["Value error, may not hold control characters"], _: ["something else"] });
    expect(fieldErrors(new Error("x"))).toEqual({ _: [] });
  });
  it("finds the pending rule ids a 409 rules_pending lists", () => {
    expect(pendingRuleIds(["rule R-15 is pending review", "rule R-2 is pending review", "hypothetical_mandate needs a table"], ["R-1", "R-15", "R-2", "R-22"])).toEqual(["R-15", "R-2"]);
  });
});

/** Files under dir whose text matches one of the patterns, one line per file (test files, which assert absence, are not scanned). */
function scan(dir: string, patterns: RegExp[], skip: string[] = []): string[] {
  const out: string[] = [];
  const walk = (d: string): void => {
    for (const name of readdirSync(d)) {
      const p = join(d, name);
      if (statSync(p).isDirectory()) {
        if (name !== "node_modules" && name !== "design-v2") walk(p);
      } else if (/\.(tsx?|mjs|js|json|css)$/.test(name) && !/\.test\./.test(name) && !skip.includes(p)) {
        const text = readFileSync(p, "utf8");
        const hit = patterns.find((re) => re.test(text));
        if (hit) out.push(`${p}: ${hit}`);
      }
    }
  };
  walk(dir);
  return out;
}
// The banned words are assembled from pieces so this file itself never names them (api/tests/test_no_bulk_approval.py scans app/src).
const BULK = [/approve[-_ ]?all/i, /approveAll/, /bulk[-_ ]?approve\b/i, new RegExp("Bulk" + "Approve"), new RegExp(["approve", "high", "confidence"].join("[-_ ]?"), "i"), new RegExp("BULK" + "_MIN_" + "CONFIDENCE"), /confidence\s*[<>]=?\s*\d/, /\d\s*[<>]=?\s*[\w.]*confidence/];
const tmp: string[] = [];
afterAll(() => tmp.forEach((d) => rmSync(d, { recursive: true, force: true })));

// Team lead 2026-11-29 (review by question, Figma v3): one exception to DC-1 is allowed and is not caught here on purpose: Finalize on a
// question approves that question's not-reviewed rules (which commit would approve by default anyway since 2026-11-23), one PATCH per
// rule by the named reviewer, never by confidence, and only once the question has no open conflict or check (review-page.test.tsx).
describe("DC-1: no bulk or confidence-threshold approval anywhere in app/src", () => {
  it("greps app/src to zero hits", () => {
    expect(scan(SRC, BULK, [join(__dirname, "review.test.ts")])).toEqual([]);
  });
  it("the grep catches a planted bulk call and a planted threshold", () => {
    const d = mkdtempSync(join(tmpdir(), "b2p-bulk-"));
    tmp.push(d);
    mkdirSync(join(d, "w"));
    writeFileSync(join(d, "w", "a.tsx"), "const go = () => api.approveAll(rules);\n");
    writeFileSync(join(d, "w", "b.ts"), "if (rule.confidence >= 0.8) approve(rule);\n");
    expect(scan(d, BULK)).toHaveLength(2);
  });
});

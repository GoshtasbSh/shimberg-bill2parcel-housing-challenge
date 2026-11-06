// Unit tests for the FIGMA PIXEL GATE built-frame filter (RUNBOOK-v3 section 1 merge rule step 2).
// They use small hand-written FRAME-MAP and STATUS texts, never the design pack, so they run on a clean checkout.
// Session F1 made them (WP3); the F1 resume run added the scoped-bill state (decision D7) with synthetic D11/M17 rows.
import { describe, expect, it } from "vitest";
import { builderIds, frameSlug, frameStateKey, parseFrameMap, parseStatus, resolveRoute, resolveScope, resolveSession, sessionFromBranch, type ScopeInput } from "./scope";

const CSV = `frame,light_node,dark_node,width,height,route_proposed,state_id,builds_it,pixel_gate_rechecked_in,data_source
D1 Questions (home),1:1,2:2,1440,2006,/,default,F2,"V10,F7",x
D2 Florida results,1:2,2:3,1440,1315.5,/fl,default,F3,"V29,F7","a, b"
W4 Data layers,1:3,2:4,1440,960,/w4,default,V28b WP2,F7,x
W6 Results with exact sliders,1:4,2:5,1440,960,/w6,default,F5 (static) + F6 (live sliders),"V30,F7",x
W6-rerunning (stale),1:5,2:6,1440,960,/w6,re-running,F6,"V31,F7",x
W8 Settings: AI provider,1:6,2:7,1440,960,/s,default,V28b WP1 (the frame v3-c does not choose is not built; F7 skips it),F7,x
W8b Settings: NaviGator only,1:7,2:8,1440,960,/s,navigator-only,V28b WP1 (only if v3-c says W8b; the frame v3-c does not choose is not built; F7 skips it),F7,x
M9 Reflow phone,1:8,2:9,390,844,/m9,default,F5,F7,x
Spec Focus states (keyboard),1:9,2:10,900,246.5,"(component spec, gallery)",focus-tab,F1,"V31,F7",x
`;

function status(rows: Array<[string, string]>, decisions: Array<[string, string]> = []): string {
  return [
    "# STATUS", "", "## Sessions", "", "| id | state | report path | merged | date |", "|---|---|---|---|---|",
    ...rows.map(([id, st]) => `| ${id} | ${st} | r | x | 2026-11-02 |`),
    "", "## Decisions", "", "| §4 item | answer | date |", "|---|---|---|",
    ...decisions.map(([k, v]) => `| ${k} | ${v} | 2026-11-02 |`),
  ].join("\n");
}

function input(over: Partial<ScopeInput> & { statusMd?: string }): ScopeInput {
  const st = parseStatus(over.statusMd ?? status([], [["v3-c", "W8 (provider choice)"]]));
  return { rows: parseFrameMap(CSV), merged: st.merged, decisions: st.decisions, session: null, figmaAll: false, required: true, hasPng: () => true, ...over };
}
const entry = (r: ReturnType<typeof resolveScope>, slug: string) => r.entries.find((e) => e.slug === slug)!;

describe("builds_it parse", () => {
  it("returns [F5, F6] for W6 and [V28b] for W4, W8 and W8b; F7 is never a builder id", () => {
    const rows = parseFrameMap(CSV);
    const by = Object.fromEntries(rows.map((r) => [r.slug, builderIds(r.builds_it)]));
    expect(by.w6).toEqual(["F5", "F6"]);
    expect(by.w4).toEqual(["V28b"]);
    expect(by.w8).toEqual(["V28b"]);
    expect(by.w8b).toEqual(["V28b"]);
    expect(Object.values(by).flat()).not.toContain("F7");
  });
  it("slugs follow the INDEX.md rule", () => {
    expect(frameSlug("D2-zoom200 (720 px reflow)")).toBe("d2-zoom200");
    expect(frameSlug("Spec Focus states (keyboard)")).toBe("spec-focus-states");
    expect(parseFrameMap(CSV).map((r) => r.slug)).toContain("w6-rerunning");
  });
});

describe("session id", () => {
  it("is taken from the branch names v3/F4 and claude/F2-x when B2P_SESSION is unset", () => {
    expect(sessionFromBranch("v3/F4")).toBe("F4");
    expect(sessionFromBranch("claude/F2-x")).toBe("F2");
    expect(sessionFromBranch("worktrees/V28b")).toBe("V28b");
    expect(sessionFromBranch("main")).toBeNull();
    expect(resolveSession({}, "claude/F2-x")).toBe("F2");
    expect(resolveSession({ B2P_SESSION: "F5" }, "claude/F2-x")).toBe("F5");
  });
  it("FIGMA_REQUIRED=1 with no id and without FIGMA_ALL exits with B2P_SESSION missing", () => {
    const r = resolveScope(input({ session: null }));
    expect(r.errors).toContain("figma-diff: B2P_SESSION missing");
  });
});

describe("built-frame filter", () => {
  it("an unmerged builder's frame is not built yet, never red", () => {
    const r = resolveScope(input({ session: "F1" }));
    expect(entry(r, "d1").state).toBe("not-built");
    expect(entry(r, "d1").note).toBe("not built yet (builder F2)");
    expect(r.errors).toEqual([]);
  });
  it("a merged builder's frame is checked", () => {
    const r = resolveScope(input({ session: "F1", statusMd: status([["F2", "READY"], ["F2", "MERGED"]], [["v3-c", "W8"]]) }));
    expect(entry(r, "d1").state).toBe("check");
  });
  it("the latest STATUS row wins", () => {
    const r = resolveScope(input({ session: "F1", statusMd: status([["F2", "MERGED"], ["F2", "IN-PROGRESS"]], [["v3-c", "W8"]]) }));
    expect(entry(r, "d1").state).toBe("not-built");
  });
  it("B2P_SESSION's own frames are checked before its MERGED row exists", () => {
    const r = resolveScope(input({ session: "F1" }));
    expect(entry(r, "spec-focus-states").state).toBe("check");
    expect(r.id).toBe("F1");
  });
  it("W6 is in scope after F5 merges, with the F6-pending mask", () => {
    const r = resolveScope(input({ session: "V30", statusMd: status([["F5", "MERGED"]], [["v3-c", "W8"]]) }));
    expect(entry(r, "w6").state).toBe("check");
    expect(entry(r, "w6").masks).toEqual(["F6-pending"]);
    expect(entry(r, "w6-rerunning").note).toBe("not built yet (builder F6)");
  });
  it("the unchosen W8/W8b is never checked, and both are skipped without a v3-c row", () => {
    const merged = status([["V28b", "MERGED"]], [["v3-c", "W8 (provider choice)"]]);
    let r = resolveScope(input({ session: "F1", statusMd: merged }));
    expect(entry(r, "w8").state).toBe("check");
    expect(entry(r, "w8b").state).toBe("unchosen");
    r = resolveScope(input({ session: "F1", statusMd: status([["V28b", "MERGED"]], [["v3-c", "W8b"]]) }));
    expect(entry(r, "w8").state).toBe("unchosen");
    expect(entry(r, "w8b").state).toBe("check");
    r = resolveScope(input({ session: "F1", statusMd: status([["V28b", "MERGED"]]) }));
    expect(entry(r, "w8").state).toBe("unchosen");
    expect(entry(r, "w8b").state).toBe("unchosen");
  });
  it("a frame named reflow-only in v3-F0b is never checked", () => {
    const md = status([["F5", "MERGED"]], [["v3-c", "W8"], ["v3-F0b", "drawn: M10; reflow-only: M9, M11"]]);
    const r = resolveScope(input({ session: "F5", statusMd: md }));
    expect(entry(r, "m9").state).toBe("reflow-only");
    expect(entry(r, "m9").note).toBe("reflow-only (v3-F0b)");
  });
  it("FIGMA_ALL=1 with F6 unmerged exits non-zero", () => {
    const md = status([["F1", "MERGED"], ["F2", "MERGED"], ["F3", "MERGED"], ["F5", "MERGED"], ["V28b", "MERGED"]], [["v3-c", "W8"]]);
    const r = resolveScope(input({ figmaAll: true, statusMd: md }));
    expect(r.errors).toContain("figma-diff: FIGMA_ALL with unmerged builder F6");
  });
  it("FIGMA_ALL=1 with every builder merged checks every frame except the unchosen one", () => {
    const md = status(["F1", "F2", "F3", "F5", "F6", "V28b"].map((id) => [id, "MERGED"] as [string, string]), [["v3-c", "W8"]]);
    const r = resolveScope(input({ figmaAll: true, statusMd: md }));
    expect(r.errors).toEqual([]);
    expect(r.entries.filter((e) => e.state === "check").map((e) => e.slug)).not.toContain("w8b");
    expect(entry(r, "w6-rerunning").state).toBe("check");
  });
  it("fails when a built frame has no PNG", () => {
    const r = resolveScope(input({ session: "F1", hasPng: (slug) => slug !== "spec-focus-states" }));
    expect(r.errors.join("\n")).toMatch(/figma-diff: built frame spec-focus-states has no PNG/);
  });
});

describe("figma state scoped-bill (decision D7, F0b frames D11 and M17)", () => {
  const CSV7 = `frame,light_node,dark_node,width,height,route_proposed,state_id,builds_it,pixel_gate_rechecked_in,data_source
D2 Florida results,16:3,74:2649,1440,1315.5,/fl/:bill/:run?view=map,default,F3,"V29,F7",x
D11 Bill scoped to one county,90:1,90:2,1440,1315.5,/fl/:bill/:run?view=map,scoped-bill,F3,F7,x
M2 Florida results (map + sheet peek),32:1233,74:5558,390,844,/fl/:bill/:run @390,sheet-peek,F3,"V29,F7",x
M17 Bill scoped (phone),90:3,90:4,390,844,/fl/:bill/:run @390,scoped-bill,F3,F7,x
`;
  const base = { frame: "", route: "/fl/:bill/:run?run_hash=<run_hash>", viewport: { width: 390, height: 844, isMobile: true, hasTouch: true, deviceScaleFactor: 1 }, screenshot: { mode: "viewport" as const, width: 390, height: 844 } as { mode: string; width: number; height: number; key?: string }, actions: [] as unknown[], figma_state: null as { value: string } | null, ready_key: "", blocked: null };
  const routes = new Map([
    ["m2", { ...base, frame: "m2", ready_key: "m2", route_proposed: "/fl/:bill/:run @390", state_id: "default" }],
    ["d2", { ...base, frame: "d2", ready_key: "d2", route: "/fl/:bill/:run?view=map&run_hash=<run_hash>", route_proposed: "/fl/:bill/:run?view=map", state_id: "default", viewport: { ...base.viewport, width: 1440, height: 1316, isMobile: false, hasTouch: false }, screenshot: { mode: "full-page", width: 1440, height: 1316 } }],
  ]);
  it("parses the rows with state_id scoped-bill and their own slugs", () => {
    const rows = parseFrameMap(CSV7);
    expect(rows.filter((r) => r.state_id === "scoped-bill").map((r) => [r.slug, r.route_proposed])).toEqual([["d11", "/fl/:bill/:run?view=map"], ["m17", "/fl/:bill/:run @390"]]);
  });
  it("resolves M17 to its own frame (keys, strings and ready key m17) on the M2 route with ?figma-state=scoped-bill, keyed apart from M2", () => {
    const rows = parseFrameMap(CSV7);
    const m17 = resolveRoute(rows.find((r) => r.slug === "m17")!, routes)!;
    const m2 = resolveRoute(rows.find((r) => r.slug === "m2")!, routes)!;
    expect(m17.frame).toBe("m17");
    expect(m17.ready_key).toBe("m17");
    expect(m17.route).toBe(m2.route);
    expect(m17.figma_state).toEqual({ value: "scoped-bill" });
    expect(m17.actions).toEqual([]);
    expect(frameStateKey(m17)).not.toBe(frameStateKey(m2));
    const d11 = resolveRoute(rows.find((r) => r.slug === "d11")!, routes)!;
    expect([d11.frame, d11.route, d11.figma_state?.value]).toEqual(["d11", routes.get("d2")!.route, "scoped-bill"]);
    expect(d11.screenshot).toEqual({ mode: "full-page", width: 1440, height: 1316 });
  });
  it("prints not built yet until the builder F3 is merged, then checks D11 and M17", () => {
    const rows = parseFrameMap(CSV7);
    const before = resolveScope(input({ rows, session: "F1" }));
    expect(entry(before, "d11").note).toBe("not built yet (builder F3)");
    expect(entry(before, "m17").state).toBe("not-built");
    const after = resolveScope(input({ rows, session: "F1", statusMd: status([["F3", "MERGED"]], [["v3-c", "W8"]]) }));
    expect(entry(after, "d11").state).toBe("check");
    expect(entry(after, "m17").state).toBe("check");
  });
});

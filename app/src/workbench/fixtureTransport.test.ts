// Tests for the figma-mode FixtureTransport: picks the frame fixture by route, figma state and viewport, answers only requests it has a
// response for (anything else throws, never the live API), returns writes without changing anything, and fixes the clock. Session F5 made them (WP1).
import { describe, expect, it } from "vitest";
import { fixtureTransport, pickFixture, type WbFixture } from "./fixtureTransport";

const fx = (frame: string, route: string, state_id: string, width: number, responses: Record<string, unknown>): WbFixture => ({
  frame,
  workbench: { route, state_id, viewport: { width, height: 900 }, clock: "2000-01-01T10:00:00Z", time_zone: "UTC", responses },
});
const LIST = [
  fx("w1", "/workbench/projects/:id", "default", 1440, { "GET /api/projects 200": [] }),
  fx("w2", "/workbench/projects/:id/draft", "default", 1440, { "GET /api/jobs 200": ["w2"] }),
  fx("w2b", "/workbench/projects/:id/draft", "provider-refused", 1440, { "GET /api/jobs 200": ["w2b"], "POST /api/projects/{project_id}/compile 409": { code: "no_model", reason: "r", items: [] } }),
  fx("w3", "/workbench/projects/:id/review", "default", 1440, {}),
  fx("m8", "/workbench/projects/:id/review", "default", 390, {}),
];

describe("FixtureTransport", () => {
  it("picks the frame by route, state and phone or desktop viewport", () => {
    expect(pickFixture(LIST, "/workbench/projects/design/draft", null, 1440)?.frame).toBe("w2");
    expect(pickFixture(LIST, "/workbench/projects/design/draft", "provider-refused", 1440)?.frame).toBe("w2b");
    expect(pickFixture(LIST, "/workbench/projects/design/review", null, 390)?.frame).toBe("m8");
    expect(pickFixture(LIST, "/workbench/projects/design/review", null, 1440)?.frame).toBe("w3");
    expect(pickFixture(LIST, "/workbench/projects/design", null, 1440)?.frame).toBe("w1");
    expect(pickFixture(LIST, "/nowhere", null, 1440)).toBeNull();
  });

  it("F5r WP-C (WCAG 1.4.10): a desktop frame read at 320 px serves its desktop fixture when the route has no phone frame", () => {
    // The 320 px reflow walk opens a desktop route at phone width; the screen must show the same data, not an empty error state.
    expect(pickFixture(LIST, "/workbench/projects/design", null, 320)?.frame).toBe("w1");
    expect(pickFixture(LIST, "/workbench/projects/design/draft", "provider-refused", 320)?.frame).toBe("w2b");
    // A route with a phone frame serves it at phone widths above 320 px (the M8 pixel shot is 390 px); the desktop side never falls back.
    expect(pickFixture(LIST, "/workbench/projects/design/review", null, 390)?.frame).toBe("m8");
    expect(pickFixture(LIST, "/workbench/projects/design/review", null, 321)?.frame).toBe("m8");
    expect(pickFixture([LIST[4]], "/workbench/projects/design/review", null, 1440)).toBeNull();
  });

  it("F5r WP-C run 3 (ruling 'F5 w3 on phone' (a)): at 320 px, the 1280 px page at 400 %, the desktop frame's data is served", () => {
    // 1.4.10 reflow is the desktop page at 320 CSS px, so W3 at 320 px names and counts what W3 at 1280 px shows, even on a route with M8.
    expect(pickFixture(LIST, "/workbench/projects/design/review", null, 320)?.frame).toBe("w3");
    expect(pickFixture([LIST[4]], "/workbench/projects/design/review", null, 320)?.frame).toBe("m8"); // no desktop frame: the phone one
  });

  it("answers from the frame fixture, with its status, and never falls back to fetch", async () => {
    const t = fixtureTransport(LIST, () => ({ pathname: "/workbench/projects/design/draft", state: "provider-refused", width: 1440 }));
    expect(await t.send({ method: "GET", path: "/api/jobs", template: "/api/jobs" })).toEqual({ status: 200, body: ["w2b"] });
    expect(await t.send({ method: "POST", path: "/api/projects/design/compile", template: "/api/projects/{project_id}/compile" })).toEqual({ status: 409, body: { code: "no_model", reason: "r", items: [] } });
    await expect(t.send({ method: "GET", path: "/api/layers", template: "/api/layers" })).rejects.toThrow(/no design fixture response for GET \/api\/layers in w2b/);
    expect(t.now()).toBe(Date.parse("2000-01-01T10:00:00Z"));
    expect(t.timeZone).toBe("UTC");
  });

  it("throws on a route with no fixture frame", async () => {
    const t = fixtureTransport(LIST, () => ({ pathname: "/workbench", state: null, width: 1440 }));
    await expect(t.send({ method: "GET", path: "/api/projects", template: "/api/projects" })).rejects.toThrow(/no design fixture frame/);
  });
});

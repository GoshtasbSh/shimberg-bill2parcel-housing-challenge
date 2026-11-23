// FixtureTransport: the workbench API transport of the Vite mode figma. It serves the API response bodies of the current frame's design
// fixture (app/src/fixtures/design-v2/workbench/<slug>.json, made by pnpm fixtures:design) and never touches the network. Session F5 made it (WP1).
// The current frame is the routes.json route + state_id (+ phone or desktop viewport); a request the frame has no response for throws.
import type { Transport, WbRequest, WbResponse } from "../api/workbench";

export type WbFixture = {
  frame: string;
  /** V28b (W7): the map's decorative parcel rectangles [x, y, w, h, class, key], design only. */
  rects?: Array<[number, number, number, number, number, string]>;
  workbench?: { route: string; state_id: string; viewport: { width: number; height: number }; clock: string; time_zone: string; responses: Record<string, unknown> };
};
export type Where = { pathname: string; state: string | null; width: number };

const PHONE_MAX = 480;
/** WCAG 1.4.10: 320 CSS px is the 1280 px desktop page at 400 % zoom, so the reflow walks read the desktop frame's data there. */
const REFLOW = 320;

function routeRe(route: string): RegExp {
  // V28b (W4): a deep-linked frame route carries its query (?tab=layers); the match is on the path only.
  const parts = route.split("?")[0].split("/").map((p) => (p.startsWith(":") ? "[^/]+" : p.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")));
  return new RegExp(`^${parts.join("/")}/?$`);
}

/**
 * The fixture whose route matches the path, whose state_id equals the figma state (default when none), on the same phone/desktop side.
 * F5r WP-C (WCAG 1.4.10): at phone width a route with no phone frame serves its desktop frame, so a desktop screen reflowed to 320 px
 * shows the same data (and the same control names) as at 1280 px. The desktop side never falls back to a phone frame.
 * F5r WP-C run 3 (ruling "F5 w3 on phone" (a), 2026-11-08): at 320 px and below the desktop frame wins even where a phone frame exists
 * (W3 and M8 share the review route), so the 320 px walk names what W3 names at 1280 px; the M8 pixel shot (390 px) keeps the M8 data.
 * A route with only a phone frame still serves it at 320 px.
 */
export function pickFixture(list: WbFixture[], pathname: string, state: string | null, width: number): WbFixture | null {
  const phone = width <= PHONE_MAX;
  const reflow = width <= REFLOW;
  const want = state ?? "default";
  let desktop: WbFixture | null = null;
  let mobile: WbFixture | null = null;
  for (const f of list) {
    const w = f.workbench;
    if (!w || w.state_id !== want || !routeRe(w.route).test(pathname)) continue;
    const side = w.viewport.width <= PHONE_MAX;
    if (!side && (!phone || reflow)) return f;
    if (side && phone && !reflow) return f;
    if (side && phone) mobile ??= f;
    if (!side && phone) desktop ??= f;
  }
  return desktop ?? mobile;
}

/** A transport over a fixture list; where() names the current route, figma state and viewport width at each call. */
export function fixtureTransport(list: WbFixture[], where: () => Where): Transport {
  const current = (): WbFixture => {
    const w = where();
    const f = pickFixture(list, w.pathname, w.state, w.width);
    if (!f) throw new Error(`figma fixture: no design fixture frame for ${w.pathname}${w.state ? ` (${w.state})` : ""}`);
    return f;
  };
  return {
    get timeZone() {
      try {
        return current().workbench?.time_zone;
      } catch {
        return "UTC";
      }
    },
    now() {
      try {
        return Date.parse(current().workbench?.clock ?? "");
      } catch {
        return 0;
      }
    },
    async send(req: WbRequest): Promise<WbResponse> {
      const f = current();
      // Session V27 (F6): a response keyed by the exact path (one saved lever point per level) wins over the template's.
      const responses = Object.entries(f.workbench?.responses ?? {});
      const find = (prefix: string) => responses.find(([k]) => k.startsWith(prefix) && /^\d{3}$/.test(k.slice(prefix.length)));
      let prefix = `${req.method} ${req.path} `;
      let hit = find(prefix);
      if (!hit) hit = find((prefix = `${req.method} ${req.template} `));
      if (!hit) throw new Error(`figma fixture: no design fixture response for ${req.method} ${req.template} in ${f.frame}`);
      // A write changes nothing: it only returns the response the fixture holds for it.
      return { status: Number(hit[0].slice(prefix.length)), body: structuredClone(hit[1]) };
    },
  };
}

const files: Record<string, WbFixture> =
  import.meta.env.MODE === "figma" ? import.meta.glob<WbFixture>("../fixtures/design-v2/workbench/*.json", { eager: true, import: "default" }) : {};

/** V28b (W7): a frame's decorative rectangles from its design fixture (figma mode only; [] elsewhere). */
export function designRects(frame: string): Array<[number, number, number, number, number, string]> {
  return Object.values(files).find((f) => f.frame === frame)?.rects ?? [];
}

/** The figma-mode transport over the loaded design fixture (an empty list outside the figma mode, so every request throws). */
export function designTransport(): Transport {
  const list = Object.values(files);
  return fixtureTransport(list, () => ({
    pathname: window.location.pathname,
    state: new URLSearchParams(window.location.search).get("figma-state"),
    width: window.innerWidth,
  }));
}

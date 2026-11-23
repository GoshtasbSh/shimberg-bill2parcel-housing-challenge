// @vitest-environment jsdom
// Tests of the figma shot readiness rule (Session V27, F6; lead 2026-11-23): a re-running lever never holds the shot, any other busy
// element does. Written before render.ts used it.
import { describe, expect, it } from "vitest";
import { frameReady } from "./ready";

const page = (html: string): Document => new DOMParser().parseFromString(`<div id="root">${html}</div>`, "text/html");

describe("frameReady", () => {
  it("a rendered route with no busy element is ready", () => expect(frameReady(page("<main>x</main>"))).toBe(true));
  it("a lever re-running a point (data-live-busy) does not hold the shot", () => {
    expect(frameReady(page('<main><section aria-busy="true" data-live-busy="">lever</section></main>'))).toBe(true);
  });
  it("any other aria-busy (a loading route or fetch) still holds it, also beside a busy lever", () => {
    expect(frameReady(page('<main aria-busy="true">loading</main>'))).toBe(false);
    expect(frameReady(page('<main><section aria-busy="true" data-live-busy=""></section><div aria-busy="true">fetch</div></main>'))).toBe(false);
  });
  it("an empty root is not ready", () => expect(frameReady(new DOMParser().parseFromString('<div id="root"></div>', "text/html"))).toBe(false));
});

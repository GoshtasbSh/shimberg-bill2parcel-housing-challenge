// When a figma frame is ready to shoot: the route rendered and nothing is still loading. Session V27 (F6) made it from render.ts: a live
// slider re-running a point is busy by design (D-3.2, the W6-rerunning frame) and carries data-live-busy, so it does not hold the shot;
// any other aria-busy (a loading route, a pending fetch) still does.
export const STILL_LOADING = "[aria-busy='true']:not([data-live-busy])";

/** True when doc has rendered into #root and holds no loading element. */
export const frameReady = (doc: Document): boolean => !!doc.querySelector("#root > *") && !doc.querySelector(STILL_LOADING);

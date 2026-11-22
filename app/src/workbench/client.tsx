// The workbench pages' access to app/src/api/workbench.ts: one API per app (live transport, or the design-fixture transport in the Vite
// mode figma), a provider so tests pass their own transport, a small load hook and the time formatters. Session F5 made it (WP1);
// WP2 made reload() awaitable and added setFigmaState for the click-reached dialog frames.
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { liveTransport, workbenchApi, type Transport, type WorkbenchApi } from "../api/workbench";
import { laterNodes } from "../fixtures/laterField";
import { designTransport } from "./fixtureTransport";

export const FIGMA = import.meta.env.MODE === "figma";

let shared: WorkbenchApi | null = null;
function defaultApi(): WorkbenchApi {
  shared ??= workbenchApi(FIGMA ? designTransport() : liveTransport());
  return shared;
}

const Ctx = createContext<WorkbenchApi | null>(null);

export function ApiProvider({ transport, children }: { transport: Transport; children: React.ReactNode }): React.JSX.Element {
  const api = useMemo(() => workbenchApi(transport), [transport]);
  return <Ctx.Provider value={api}>{children}</Ctx.Provider>;
}

export function useApi(): WorkbenchApi {
  return useContext(Ctx) ?? defaultApi();
}

export type Load<T> = { state: "pending" } | { state: "error"; error: unknown } | { state: "ready"; data: T };

/** Runs load() on mount and whenever deps change; reload() runs it again without the pending flash and resolves when it is in (WP2). */
export function useLoad<T>(load: () => Promise<T>, deps: unknown[]): Load<T> & { reload: () => Promise<void> } {
  const [s, set] = useState<Load<T>>({ state: "pending" });
  const fn = useRef(load);
  fn.current = load;
  const seq = useRef(0);
  const run = useCallback((): Promise<void> => {
    const n = ++seq.current;
    return fn.current().then(
      (data) => void (n === seq.current && set({ state: "ready", data })),
      (error: unknown) => void (n === seq.current && set({ state: "error", error })),
    );
  }, []);
  useEffect(() => {
    set({ state: "pending" });
    void run();
    return () => {
      seq.current++;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  return { ...s, reload: run };
}

/** Figma keys: k("Main[0]/...") is "<frame>/Main[0]/..." in the Vite mode figma and undefined elsewhere (no attribute shipped). */
export function keyer(frame: string): (path?: string) => string | undefined {
  return (path) => (FIGMA ? (path ? `${frame}/${path}` : frame) : undefined);
}

/**
 * Texts the frame draws that no API field carries (listed in the F5 report as a TEAM NOTE): in the Vite mode figma the design strings
 * under one parent key, in node order (laterField.ts is the only reader of the design file); in any other mode an empty list.
 */
export function designTexts(frame: string, parent: string): Array<{ key: string; value: string }> {
  if (!FIGMA) return [];
  const pre = `${frame}/${parent}/`;
  return laterNodes(frame)
    .filter((n) => {
      if (!n.key.startsWith(pre)) return false;
      const rest = n.key.slice(pre.length);
      // A direct child: no "/" below the parent, or a text named by its own characters that hold a "/" ("max du/acre[0]", WP2).
      return !rest.includes("/") || (rest.startsWith(n.value) && /^\[\d+\]$/.test(rest.slice(n.value.length)));
    })
    .map((n) => ({ key: n.key.slice(frame.length + 1), value: n.value }));
}

/** The first design text under parent in figma mode, else the live text built from the API. */
export function designOr(frame: string, parent: string, live: string): string {
  return designTexts(frame, parent)[0]?.value ?? live;
}

/** "4 s", "11 s", "2 min 40 s": whole seconds, minutes from 60 s. */
export function elapsed(seconds: number): string {
  const s = Math.max(0, Math.round(seconds));
  return s < 60 ? `${s} s` : `${Math.floor(s / 60)} min ${s % 60} s`;
}

/** Clock time in the transport's zone (the viewer's own zone live): "14:02" or with seconds "14:05:12". */
export function clock(iso: string | null | undefined, timeZone: string | undefined, seconds = false): string {
  if (!iso) return "";
  return new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", ...(seconds ? { second: "2-digit" } : {}), hourCycle: "h23", timeZone }).format(new Date(iso));
}

/** "12 Oct" in the transport's zone. */
export function dayMonth(iso: string, timeZone: string | undefined): string {
  return new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short", timeZone }).format(new Date(iso));
}

/**
 * Figma mode only (WP2): a dialog frame reached by a click (W3 -> W3c, W3d, W3e per links.json) is its own design fixture, picked by
 * routes.json route + state_id. This sets that state as ?figma-state on the current URL (null removes it) so the FixtureTransport serves
 * the destination frame's responses; it never runs outside the Vite mode figma.
 */
export function setFigmaState(state: string | null): void {
  if (!FIGMA) return;
  const url = new URL(window.location.href);
  if (state) url.searchParams.set("figma-state", state);
  else url.searchParams.delete("figma-state");
  window.history.replaceState(window.history.state, "", url);
}

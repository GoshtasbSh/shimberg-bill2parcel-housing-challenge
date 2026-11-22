// The one shared page wrapper of the public site (RUNBOOK-v3 F2, ARCH-18, section 5.0 states without a frame): PageState renders a
// DataSource result as pending (the D2-loading pattern, aria-busy), refused (the V09 refusal page), unknown run, superseded (read-only
// with the "superseded by <run>" banner) or the page, with the FIXTURE banner whenever the data is a fixture. Session F2 made it (WP3).
//
// How a page uses it (every public page that reads data must; the route harness app/src/data/routes-variants.test.tsx checks it):
//   const src = useDataSource();                      // app/src/data/context.tsx
//   const run = useRouteRunHash();                    // ?run_hash= of the route
//   const shell = useUnit(() => src.shell(run), [src, run]);
//   const both = combine(shell, useUnit(() => src.run(run), [src, run]));   // several units: one result
//   return <PageState result={both}>{([s, r], view) => <D7Body shell={s} run={r} readOnly={view.readOnly} />}</PageState>;
// The page renders numbers only inside the children function, so no number shows before the validator passed. When view.readOnly is
// true (superseded) the page hides every control that changes anything. useFocusH1 is exported for V28 to wire focus to the route h1.
// Built from F1 kit components (Card, FixtureBanner, the callout and t-* classes) with no pixel gate. Strings: the spec quotes and the
// D2-loading frame sentence only (vocab.ts has none for these states; session report TEAM NOTE).
import { Component, lazy, Suspense, useEffect, useLayoutEffect, useRef, useState, type DependencyList, type RefObject } from "react";
import { Link, useLocation } from "react-router";
import { REFUSAL_TITLE } from "../gate/refusalTitle";
import { Card } from "../kit/Card";
import { FixtureBanner } from "../kit/FixtureBanner";
import type { Result } from "./source";

/** ARCH-18 unknown-run page title (11-ARCHITECTURE.md ARCH-18 quote). */
export const UNKNOWN_RUN_TITLE = "This run is not in this workspace";
/** ARCH-18 superseded banner, followed by the newer run_hash ("superseded by <run>"). */
export const SUPERSEDED_PREFIX = "superseded by ";
/** The D2-loading frame's answer-panel sentence (the part with no run number in it). */
export const PENDING_TEXT = "Numbers never appear until they are loaded and checked against the run hash.";

/** A result while it loads ("pending") or after its load threw ("error": a missing file or a failed request). */
export type PageResult<T> = { status: "pending" } | { status: "error" } | Result<T>;
export type View = { fixture: boolean; readOnly: boolean; supersededBy: string | null };

/** Runs one DataSource call per change of deps and returns its PageResult; a stale answer never replaces a newer one. */
export function useUnit<T>(load: () => Promise<Result<T>>, deps: DependencyList): PageResult<T> {
  const [state, setState] = useState<PageResult<T>>({ status: "pending" });
  useEffect(() => {
    let live = true;
    setState({ status: "pending" });
    load().then(
      (r) => live && setState(r),
      () => live && setState({ status: "error" }),
    );
    return () => {
      live = false;
    };
    // The caller names the deps, as with useEffect.
  }, deps);
  return state;
}

type Values<T extends readonly unknown[]> = { [K in keyof T]: PageResult<T[K]> };

/** Several units as one result: pending, then error, refused and unknown win in that order; else a tuple of the values. */
export function combine<T extends readonly unknown[]>(...results: Values<T>): PageResult<T> {
  const list = results as readonly PageResult<unknown>[];
  for (const s of ["pending", "error", "refused", "unknown_run"] as const) {
    const hit = list.find((r) => r.status === s);
    if (hit) return hit as PageResult<T>;
  }
  const done = list as ReadonlyArray<Extract<PageResult<unknown>, { figure: unknown }>>;
  const figure = done.map((r) => r.figure) as unknown as T;
  const fixture = done.some((r) => r.fixture);
  const sup = done.find((r) => r.status === "superseded");
  return sup?.status === "superseded" ? { status: "superseded", superseded: true, by: sup.by, figure, fixture } : { status: "ok", ok: true, figure, fixture };
}

const page: React.CSSProperties = { padding: "24px 16px", maxWidth: 720, margin: "0 auto", color: "var(--text-primary)" };
const wrap: React.CSSProperties = { overflowWrap: "anywhere", wordBreak: "break-all" };

// Session F5r (lead ruling j, ARCH-18 first-route budget): the refusal page shows only when a run fails the validator, so it is its own
// lazy chunk; while it loads the pending state shows (no number, aria-busy). If the chunk itself fails to load (the network or chunk
// error state where a refusal is needed most), the error boundary shows MinimalRefusal: the same main landmark, alert and h1 name as
// RefusalPage, with the run_hash, so the page never goes blank (lead gate BUG, 2026-11-09).
type RefusalProps = { run_hash: string | null; schema_version: string | null };
const RefusalPage = lazy(() => import("../gate/RefusalPage").then((m) => ({ default: m.RefusalPage })));

export function MinimalRefusal({ run_hash }: RefusalProps): React.JSX.Element {
  const h1 = useRef<HTMLHeadingElement>(null);
  useEffect(() => h1.current?.focus(), []);
  return (
    <main style={page} aria-labelledby="refusal-title" data-page-state="refused-minimal">
      <Card as="section">
        <div role="alert">
          <h1 id="refusal-title" ref={h1} tabIndex={-1} className="t-heading-h1" style={{ margin: 0, outline: "none" }}>
            {REFUSAL_TITLE}
          </h1>
        </div>
        <p className="t-mono-small" style={{ margin: "12px 0 0", ...wrap }}>
          {run_hash ?? "unknown"}
        </p>
      </Card>
    </main>
  );
}

class RefusalBoundary extends Component<RefusalProps & { children: React.ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError(): { failed: boolean } {
    return { failed: true };
  }
  render(): React.ReactNode {
    return this.state.failed ? <MinimalRefusal run_hash={this.props.run_hash} schema_version={this.props.schema_version} /> : this.props.children;
  }
}

function Refusal(props: RefusalProps): React.JSX.Element {
  return (
    <RefusalBoundary {...props}>
      <Suspense fallback={<Pending />}>
        <RefusalPage {...props} />
      </Suspense>
    </RefusalBoundary>
  );
}

/** The same route with another run_hash (routes.json data routes carry it as ?run_hash=). */
function useRunHref(): (run_hash: string) => string {
  const { pathname, search } = useLocation();
  return (run_hash) => {
    const q = new URLSearchParams(search);
    q.set("run_hash", run_hash);
    return `${pathname}?${q.toString()}`;
  };
}

function Pending(): React.JSX.Element {
  return (
    <main id="main" style={page} aria-busy="true" aria-live="polite" data-page-state="pending">
      <Card as="section">
        <p className="t-body-small" style={{ margin: 0, color: "var(--text-secondary)" }}>
          {PENDING_TEXT}
        </p>
      </Card>
    </main>
  );
}

function Unknown({ latest, href }: { latest: string | null; href: string | null }): React.JSX.Element {
  return (
    <main id="main" style={page} data-page-state="unknown_run">
      <Card as="section">
        <h1 className="t-heading-h1" tabIndex={-1} style={{ margin: 0, outline: "none" }}>
          {UNKNOWN_RUN_TITLE}
        </h1>
        {latest && href ? (
          <p className="t-mono-small" style={{ margin: "12px 0 0", ...wrap }}>
            <Link to={href}>{latest}</Link>
          </p>
        ) : null}
      </Card>
    </main>
  );
}

function SupersededBanner({ by, href }: { by: string; href: string }): React.JSX.Element {
  return (
    <div className="callout warn" role="status" aria-label={`${SUPERSEDED_PREFIX}${by}`} data-page-state="superseded" style={{ borderRadius: 0, ...wrap }}>
      <span>{SUPERSEDED_PREFIX}</span>
      <Link className="t-mono-small" to={href}>
        {by}
      </Link>
    </div>
  );
}

export type PageStateProps<T> = {
  result: PageResult<T>;
  children: (value: T, view: View) => React.ReactNode;
  /** The link for another run of this bill; default: the same route with ?run_hash= replaced. */
  runHref?: (run_hash: string) => string;
};

export function PageState<T>({ result, children, runHref }: PageStateProps<T>): React.JSX.Element {
  const sameRoute = useRunHref();
  const href = runHref ?? sameRoute;
  switch (result.status) {
    case "pending":
      return <Pending />;
    case "error":
      return <Refusal run_hash={null} schema_version={null} />;
    case "refused":
      return <Refusal run_hash={result.run_hash} schema_version={result.schema_version} />;
    case "unknown_run":
      return <Unknown latest={result.latest_run_of_bill} href={result.latest_run_of_bill ? href(result.latest_run_of_bill) : null} />;
    case "superseded":
      return (
        <>
          <FixtureBanner fixture={result.fixture} />
          <SupersededBanner by={result.by} href={href(result.by)} />
          {children(result.figure, { fixture: result.fixture, readOnly: true, supersededBy: result.by })}
        </>
      );
    case "ok":
      return (
        <>
          <FixtureBanner fixture={result.fixture} />
          {children(result.figure, { fixture: result.fixture, readOnly: false, supersededBy: null })}
        </>
      );
  }
}

/**
 * ARCH-18 focus to the route h1: on mount, on a route change (the path or the ?geo= place) and whenever `settle` changes (pass the
 * result status), focus the first h1 inside `container` (else in the document), giving it tabIndex -1 when it has none. Other query
 * changes (?view= Map or Table, the phone sheet snap) keep focus on the control that made them (D-3.2; Session V28 checker fix).
 */
export function useFocusH1(container?: RefObject<HTMLElement | null>, settle?: unknown): void {
  const { pathname, search } = useLocation();
  const geo = new URLSearchParams(search).get("geo");
  useLayoutEffect(() => {
    const h1 = (container?.current ?? document).querySelector<HTMLHeadingElement>("h1");
    if (!h1) return;
    if (!h1.hasAttribute("tabindex")) h1.tabIndex = -1;
    h1.focus();
  }, [container, pathname, geo, settle]);
}

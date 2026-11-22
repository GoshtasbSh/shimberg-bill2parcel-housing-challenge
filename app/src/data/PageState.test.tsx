// Tests for the shared page wrapper (PageState, useUnit, combine), the DataSource context and the focus-to-h1 hook.
// Session F2 made them (WP3), written before the code: each result variant renders its state and never a partial page.
import { act, render, screen, waitFor } from "@testing-library/react";
import { useRef } from "react";
import { MemoryRouter, Route, Routes, useNavigate } from "react-router";
import { describe, expect, it } from "vitest";
import { REFUSAL_TITLE } from "../gate/RefusalPage";
import { DataSourceProvider, useDataSource, useRouteRunHash } from "./context";
import { FixtureSource, SYNTHETIC_RUNS } from "./fixtureSource";
import { combine, PageState, PENDING_TEXT, SUPERSEDED_PREFIX, UNKNOWN_RUN_TITLE, useFocusH1, useUnit, type PageResult } from "./PageState";
import type { Result } from "./source";

const ok: Result<string> = { status: "ok", ok: true, figure: "value", fixture: false };
const okFixture: Result<string> = { ...ok, fixture: true };
const refused: Result<string> = { status: "refused", refused: true, schema_version: "2.0.0", run_hash: "b".repeat(64) };
const unknown: Result<string> = { status: "unknown_run", unknown_run: true, latest_run_of_bill: "c".repeat(64) };
const superseded: Result<string> = { status: "superseded", superseded: true, by: "d".repeat(64), figure: "value", fixture: true };

function show(result: PageResult<string>, path = `/fl/hb1/r?run_hash=${"a".repeat(64)}`) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <PageState result={result}>{(v, view) => <h1>{`page ${v}${view.readOnly ? " read-only" : ""}`}</h1>}</PageState>
    </MemoryRouter>,
  );
}

describe("PageState", () => {
  it("pending: aria-busy, the D2-loading sentence, no page and no number", () => {
    const { container } = show({ status: "pending" });
    expect(container.querySelector("[aria-busy='true']")).not.toBeNull();
    expect(screen.getByText(PENDING_TEXT)).toBeInTheDocument();
    expect(screen.queryByText(/page/)).toBeNull();
    expect(container.textContent).not.toMatch(/\d/);
  });
  it("ok without fixture: the page and no FIXTURE banner", () => {
    const { container } = show(ok);
    expect(screen.getByRole("heading", { name: "page value" })).toBeInTheDocument();
    expect(container.querySelector(".fixture-banner")).toBeNull();
  });
  it("ok with fixture: the FIXTURE banner (ARCH-18)", () => {
    const { container } = show(okFixture);
    expect(container.querySelector(".fixture-banner")).not.toBeNull();
  });
  // Session F5r (lead ruling j): the refusal page is a lazy chunk, so these wait for it; the page never shows meanwhile.
  it("refused: the V09 refusal page with the run_hash and schema_version, never the page", async () => {
    show(refused);
    expect(screen.queryByText(/page/)).toBeNull();
    expect(await screen.findByRole("heading", { name: REFUSAL_TITLE })).toBeInTheDocument();
    expect(screen.getByText("2.0.0")).toBeInTheDocument();
    expect(screen.queryByText(/page/)).toBeNull();
  });
  it("error (a load that failed): the refusal page, never a partial render", async () => {
    show({ status: "error" });
    expect(await screen.findByRole("heading", { name: REFUSAL_TITLE })).toBeInTheDocument();
  });
  it("unknown_run: the ARCH-18 page with a link to the latest run of the bill on the same route", () => {
    show(unknown);
    expect(screen.getByRole("heading", { level: 1, name: UNKNOWN_RUN_TITLE })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "c".repeat(64) })).toHaveAttribute("href", `/fl/hb1/r?run_hash=${"c".repeat(64)}`);
  });
  it("unknown_run with no latest run: the title and no link", () => {
    show({ ...unknown, latest_run_of_bill: null } as Result<string>);
    expect(screen.getByRole("heading", { name: UNKNOWN_RUN_TITLE })).toBeInTheDocument();
    expect(screen.queryByRole("link")).toBeNull();
  });
  it("superseded: read-only page, the banner linking the newer run, and the FIXTURE banner", () => {
    const { container } = show(superseded);
    expect(screen.getByRole("heading", { name: "page value read-only" })).toBeInTheDocument();
    const banner = screen.getByRole("status", { name: /superseded by/ });
    expect(banner).toHaveTextContent(`${SUPERSEDED_PREFIX}${"d".repeat(64)}`);
    expect(screen.getByRole("link", { name: "d".repeat(64) })).toHaveAttribute("href", `/fl/hb1/r?run_hash=${"d".repeat(64)}`);
    expect(container.querySelector(".fixture-banner")).not.toBeNull();
  });
  it("uses the strings the spec quotes (ARCH-18, D2-loading frame)", () => {
    expect(UNKNOWN_RUN_TITLE).toBe("This run is not in this workspace");
    expect(SUPERSEDED_PREFIX).toBe("superseded by ");
    expect(PENDING_TEXT).toBe("Numbers never appear until they are loaded and checked against the run hash.");
  });
});

describe("combine", () => {
  it("pending wins, then error, refused, unknown; otherwise a tuple, superseded and fixture when any is", () => {
    expect(combine(ok, { status: "pending" }).status).toBe("pending");
    expect(combine(ok, { status: "error" }, refused).status).toBe("error");
    expect(combine(ok, unknown, refused)).toEqual(refused);
    expect(combine(ok, unknown)).toEqual(unknown);
    expect(combine(ok, ok)).toEqual({ status: "ok", ok: true, figure: ["value", "value"], fixture: false });
    expect(combine(ok, superseded)).toEqual({ status: "superseded", superseded: true, by: "d".repeat(64), figure: ["value", "value"], fixture: true });
  });
});

describe("DataSource context and useUnit", () => {
  function ShellPage(): React.JSX.Element {
    const src = useDataSource();
    const run = useRouteRunHash();
    const shell = useUnit(() => src.shell(run), [src, run]);
    return <PageState result={shell}>{(s) => <h1>{`places ${s.places.length}`}</h1>}</PageState>;
  }
  const at = (run: string, source = FixtureSource()) =>
    render(
      <DataSourceProvider source={source}>
        <MemoryRouter initialEntries={[`/x?run_hash=${run}`]}>
          <ShellPage />
        </MemoryRouter>
      </DataSourceProvider>,
    );
  it("reads the route run_hash, starts pending, then settles ok with the FIXTURE banner", async () => {
    const { container } = at(SYNTHETIC_RUNS.ok);
    expect(container.querySelector("[aria-busy='true']")).not.toBeNull();
    expect(await screen.findByRole("heading", { name: "places 3" })).toBeInTheDocument();
    expect(container.querySelector(".fixture-banner")).not.toBeNull();
  });
  it.each([
    [SYNTHETIC_RUNS.refusedSchema, REFUSAL_TITLE],
    [SYNTHETIC_RUNS.refusedInvalid, REFUSAL_TITLE],
    [SYNTHETIC_RUNS.unknown, UNKNOWN_RUN_TITLE],
    ["not-a-hash", UNKNOWN_RUN_TITLE],
  ])("run %s settles on %s", async (run, title) => {
    at(run);
    expect(await screen.findByRole("heading", { name: title })).toBeInTheDocument();
  });
  it("a rejected load settles on the refusal page", async () => {
    const failing = { ...FixtureSource(), shell: () => Promise.reject(new Error("missing file")) };
    at(SYNTHETIC_RUNS.ok, failing);
    expect(await screen.findByRole("heading", { name: REFUSAL_TITLE })).toBeInTheDocument();
  });
  it("without a provider, useDataSource falls back to FixtureSource", async () => {
    render(
      <MemoryRouter initialEntries={[`/x?run_hash=${SYNTHETIC_RUNS.superseded}`]}>
        <ShellPage />
      </MemoryRouter>,
    );
    expect(await screen.findByRole("status", { name: /superseded by/ })).toBeInTheDocument();
  });
});

describe("useFocusH1 (ARCH-18 focus to the route h1, ready for V28)", () => {
  function Page({ settle }: { settle: string }): React.JSX.Element {
    const ref = useRef<HTMLDivElement>(null);
    useFocusH1(ref, settle);
    const go = useNavigate();
    return (
      <div ref={ref}>
        <button type="button" onClick={() => go("/b")}>next</button>
        <h1>{`title ${settle}`}</h1>
      </div>
    );
  }
  it("focuses the h1 (tabIndex -1) on mount, on settle and on every route change", async () => {
    const { rerender } = render(
      <MemoryRouter initialEntries={["/a"]}>
        <Routes>
          <Route path="*" element={<Page settle="pending" />} />
        </Routes>
      </MemoryRouter>,
    );
    const h1 = screen.getByRole("heading", { level: 1 });
    expect(h1).toHaveAttribute("tabindex", "-1");
    expect(document.activeElement).toBe(h1);
    screen.getByRole("button").focus();
    rerender(
      <MemoryRouter initialEntries={["/a"]}>
        <Routes>
          <Route path="*" element={<Page settle="ok" />} />
        </Routes>
      </MemoryRouter>,
    );
    expect(document.activeElement).toBe(screen.getByRole("heading", { level: 1 }));
    screen.getByRole("button").focus();
    act(() => screen.getByRole("button").click());
    await waitFor(() => expect(document.activeElement).toBe(screen.getByRole("heading", { level: 1 })));
  });
});

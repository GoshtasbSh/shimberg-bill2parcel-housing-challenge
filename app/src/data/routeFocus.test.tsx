// ARCH-18 and D-3.3 focus checks on every public route that renders PageState: after navigation the route h1 has focus in each
// settled state (ok, superseded, refused, unknown run), on desktop and phone; D-3.2 keeps focus on a same-page control (the Map or
// Table toggle) while a place change moves it to the h1. Session V28 made them (BN checker fix, 2026-11-16).
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, useNavigate, type NavigateFunction } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import App from "../App";
import { RESULTS } from "../content/results";
import { SYNTHETIC_RUNS } from "./fixtureSource";

const ROUTES = ["/", "/how-it-works", "/fl/hb-1/r1", "/fl/hb-1/r1/why", "/fl/hb-1/r1/reproduce", "/fl/hb-1/r1/compare", "/fl/hb-1/r1/rules", "/fl/hb-1/r1/note", "/ut/hb-1/r1", "/fl/hb-1/r1?geo=county:12001", "/fl/hb-1/r1?geo=district:synthetic-district-1"];
const STATES = [
  ["ok", SYNTHETIC_RUNS.ok],
  ["superseded", SYNTHETIC_RUNS.superseded],
  ["refused", SYNTHETIC_RUNS.refusedSchema],
  ["unknown run", SYNTHETIC_RUNS.unknown],
  ["malformed run_hash", "nothex"],
] as const;
const at = (route: string, run: string) => `${route}${route.includes("?") ? "&" : "?"}run_hash=${run}`;

function phone(on: boolean) {
  vi.stubGlobal("matchMedia", (q: string) => ({ matches: on && q.includes("max-width"), media: q, addEventListener: () => {}, removeEventListener: () => {} }));
}
afterEach(() => vi.unstubAllGlobals());

async function h1Focused(): Promise<void> {
  await waitFor(
    () => {
      const h1 = document.querySelector("h1");
      expect(h1).not.toBeNull();
      expect(document.activeElement).toBe(h1);
    },
    { timeout: 5000 },
  );
}

describe("ARCH-18: the route h1 has focus after navigation, in every settled state", () => {
  for (const device of ["desktop", "phone"] as const) {
    describe(device, () => {
      for (const route of ROUTES) {
        it.each(STATES)(`${route}: %s`, { timeout: 15000 }, async (_, run) => {
          phone(device === "phone");
          render(<MemoryRouter initialEntries={[at(route, run)]}><App /></MemoryRouter>);
          await h1Focused();
        });
      }
    });
  }
});

describe("D-3.2: a same-page control keeps focus; a place change moves it to the h1", () => {
  let go: NavigateFunction = () => undefined;
  function Nav(): null {
    go = useNavigate();
    return null;
  }
  it("the Table toggle keeps focus on the pressed control, then ?geo= moves focus to the h1", { timeout: 15000 }, async () => {
    phone(false);
    render(
      <MemoryRouter initialEntries={[at("/fl/hb-1/r1", SYNTHETIC_RUNS.ok)]}>
        <Nav />
        <App />
      </MemoryRouter>,
    );
    await h1Focused();
    const table = (await screen.findAllByRole("button", { name: RESULTS.table }, { timeout: 5000 }))[0];
    table.focus();
    fireEvent.click(table);
    await waitFor(() => expect(table).toHaveAttribute("aria-pressed", "true"));
    await act(async () => {
      await new Promise((r) => setTimeout(r, 50));
    });
    expect(document.activeElement).toBe(table);
    await act(async () => {
      await go(at("/fl/hb-1/r1?view=table&geo=county:12001", SYNTHETIC_RUNS.ok));
    });
    await h1Focused();
  });
});

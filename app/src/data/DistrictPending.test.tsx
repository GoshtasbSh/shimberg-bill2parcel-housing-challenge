// Tests for the D-3.3 district card: ?geo=district:<id> on the Florida results route shows "District numbers pending plan
// confirmation" and no number until the district plan is confirmed. Session V28 made them (BN-2), with the unknown-run and
// superseded checks for the same route.
import { render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import App from "../App";
import { DISTRICT_PENDING } from "./DistrictPending";
import { SUPERSEDED_PREFIX, UNKNOWN_RUN_TITLE } from "./PageState";

const CAFE = "cafe".repeat(16);
const route = (geo: string, run = CAFE) => `/fl/hb-1/r1?geo=${geo}&run_hash=${run}`;
const main = () => document.querySelector("main");

describe("D-3.3 district-pending card", () => {
  it("quotes the D-3.3 sentence", () => {
    expect(DISTRICT_PENDING).toBe("District numbers pending plan confirmation");
  });
  it("names a district of the run from the place list and shows no number", async () => {
    render(<MemoryRouter initialEntries={[route("district:synthetic-district-1")]}><App /></MemoryRouter>);
    const h1 = await screen.findByRole("heading", { level: 1, name: "Example District 1 (synthetic)" }, { timeout: 5000 });
    expect(screen.getByText(`${DISTRICT_PENDING}.`)).toBeInTheDocument();
    expect(main()?.textContent?.replace("Example District 1 (synthetic)", "")).not.toMatch(/\d/);
    await waitFor(() => expect(document.activeElement).toBe(h1));
  });
  it("shows the same card, titled by the sentence, for a district the run does not list", async () => {
    render(<MemoryRouter initialEntries={[route("district:nope")]}><App /></MemoryRouter>);
    expect(await screen.findByRole("heading", { level: 1, name: `${DISTRICT_PENDING}.` }, { timeout: 5000 })).toBeInTheDocument();
    expect(main()?.textContent).not.toMatch(/\d/);
  });
  it("a malformed run_hash shows the unknown-run page, never the card", async () => {
    render(<MemoryRouter initialEntries={[route("district:synthetic-district-1", "nothex")]}><App /></MemoryRouter>);
    expect(await screen.findByRole("heading", { level: 1, name: UNKNOWN_RUN_TITLE }, { timeout: 5000 })).toBeInTheDocument();
    expect(screen.queryByText(`${DISTRICT_PENDING}.`)).toBeNull();
  });
  it("a superseded run keeps the card under the superseded banner", async () => {
    render(<MemoryRouter initialEntries={[route("district:synthetic-district-1", "dead".repeat(16))]}><App /></MemoryRouter>);
    await screen.findByText(`${DISTRICT_PENDING}.`, undefined, { timeout: 5000 });
    expect(screen.getByRole("status", { name: new RegExp(`^${SUPERSEDED_PREFIX}`) })).toBeInTheDocument();
  });
});

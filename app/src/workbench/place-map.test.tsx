// Tests for the run's place map (team lead 2026-11-25: the results showed a grey Florida outline, so where a bill adds homes could not
// be seen): each city and the unincorporated land coloured by its median change, a legend, the numbers in a table for screen readers
// and keyboard users, and a city chosen from the map or the table. Written first by the lead on 2026-11-25.
import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { PlaceMapData } from "./PlaceMap";
import { MapCanvas, PlaceCard, PlaceMapView, PlaceRank, changeClass } from "./PlaceMap";

const MAP: PlaceMapData = {
  scenario: "bill",
  view_box: [0, -100, 100, 100],
  map_box: [-82.7, 29.4, -82.0, 29.9],
  shapes: [
    { id: "county:12001", kind: "county", name: null, d: "M0 -100L100 -100L100 0L0 0Z", area: 10000, median: 925, p10: 300, p90: 1500 },
    { id: "rest:12001", kind: "rest", name: null, d: "M0 -100L50 -100L50 0L0 0Z", area: 5000, median: 120, p10: 10, p90: 300 },
    { id: "place:1225175", kind: "place", name: "Gainesville", d: "M50 -100L100 -100L100 -50L50 -50Z", area: 2500, median: 800, p10: 250, p90: 1300 },
    { id: "place:1200375", kind: "place", name: "Alachua", d: "M50 -50L100 -50L100 0L50 0Z", area: 2500, median: 0, p10: 0, p90: 0 },
  ],
};

describe("PlaceMapView", () => {
  it("draws every city and the unincorporated land, and lists their numbers in a table", () => {
    render(<PlaceMapView map={MAP} county="Alachua" />);
    const fig = screen.getByRole("figure", { name: /Where the change lands: Alachua by city/ });
    expect(fig.querySelectorAll("path[data-kind='place']").length).toBe(2);
    expect(fig.querySelectorAll("path[data-kind='rest']").length).toBe(1);
    const table = screen.getByRole("table", { name: /Homes added or lost by city/ });
    const rows = within(table).getAllByRole("row");
    expect(rows[1].textContent).toMatch(/Gainesville.*\+800.*\+250 to \+1,300/);
    expect(within(table).getByText(/Unincorporated Alachua/)).toBeTruthy();
    expect(within(table).getByText(/Alachua County total/)).toBeTruthy();
  });

  it("colours a gain, a zero and a loss on the theme's diverging scale", () => {
    expect(changeClass(800, 800)).toBe("gain-3");
    expect(changeClass(120, 800)).toBe("gain-1");
    expect(changeClass(0, 800)).toBe("zero");
    expect(changeClass(-500, 800)).toBe("loss-2");
  });

  it("choosing a city in the table marks it on the map and calls back", () => {
    const onPick = vi.fn();
    render(<PlaceMapView map={MAP} county="Alachua" onPick={onPick} />);
    fireEvent.click(screen.getByRole("button", { name: /Gainesville/ }));
    expect(onPick).toHaveBeenCalledWith("place:1225175");
    expect(document.querySelector("path[data-id='place:1225175']")?.getAttribute("class")).toMatch(/picked/);
  });
});

describe("PlaceMapView details (team lead 2026-11-25: clicking a city showed nothing)", () => {
  it("explains what the colours mean before anything is picked", () => {
    render(<PlaceMapView map={MAP} county="Alachua" />);
    expect(screen.getByRole("region", { name: "Place details" }).textContent).toMatch(/Click a city or the unincorporated land/);
    expect(screen.getByText(/compared with today/)).toBeTruthy();
  });

  it("clicking a city on the map shows its numbers, its share of the county and a parcel search", () => {
    const onFind = vi.fn();
    render(<PlaceMapView map={MAP} county="Alachua" onFind={onFind} />);
    fireEvent.click(document.querySelector("path[data-id='place:1225175']") as Element);
    const panel = screen.getByRole("region", { name: "Place details" });
    expect(panel.textContent).toMatch(/Gainesville/);
    expect(panel.textContent).toMatch(/\+800 homes/);
    expect(panel.textContent).toMatch(/\+250 to \+1,300/);
    expect(panel.textContent).toMatch(/86% of the county's change/);
    fireEvent.click(within(panel).getByRole("button", { name: "Find parcels in Gainesville" }));
    expect(onFind).toHaveBeenCalledWith("Gainesville");
  });

  it("the unincorporated land has no parcel search by city", () => {
    render(<PlaceMapView map={MAP} county="Alachua" onFind={vi.fn()} />);
    fireEvent.click(document.querySelector("path[data-id='rest:12001']") as Element);
    const panel = screen.getByRole("region", { name: "Place details" });
    expect(panel.textContent).toMatch(/Unincorporated Alachua/);
    expect(within(panel).queryByRole("button", { name: /Find parcels/ })).toBeNull();
  });
});

describe("map pieces of the map-first layout (Figma R1a, R2a)", () => {
  it("PlaceRank lists every place and the unincorporated land by change, largest first, and picks one", () => {
    const onPick = vi.fn();
    render(<PlaceRank map={MAP} county="Alachua" picked="place:1225175" onPick={onPick} />);
    const rows = screen.getAllByRole("button");
    expect(rows.map((r) => r.textContent?.replace(/\s+/g, " ").trim())).toEqual([
      expect.stringMatching(/^Gainesville.*\+800$/),
      expect.stringMatching(/^Unincorporated Alachua.*\+120$/),
      expect.stringMatching(/^Alachua.*0$/),
    ]);
    expect(rows[0].getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(rows[2]);
    expect(onPick).toHaveBeenCalledWith("place:1200375");
  });

  it("PlaceCard shows the numbers, a parcel search for a city, and closes", () => {
    const onFind = vi.fn();
    const onClose = vi.fn();
    const g = MAP.shapes[2];
    render(<PlaceCard shape={g} county="Alachua" total={MAP.shapes[0]} onFind={onFind} onClose={onClose} />);
    const card = screen.getByRole("dialog", { name: "Gainesville" });
    expect(card.textContent).toMatch(/\+800 homes/);
    expect(card.textContent).toMatch(/\+250 to \+1,300/);
    expect(card.textContent).toMatch(/86% of the county's change/);
    fireEvent.click(within(card).getByRole("button", { name: "Find parcels here" }));
    expect(onFind).toHaveBeenCalledWith("Gainesville");
    fireEvent.click(within(card).getByRole("button", { name: "Close" }));
    expect(onClose).toHaveBeenCalled();
  });

  it("MapCanvas picks a place by click and shows the legend", () => {
    const onPick = vi.fn();
    render(<MapCanvas map={MAP} county="Alachua" picked={null} onPick={onPick} basemap={false} />);
    fireEvent.click(document.querySelector("path[data-id='rest:12001']") as Element);
    expect(onPick).toHaveBeenCalledWith("rest:12001");
    expect(screen.getByText(/Change in homes vs today/)).toBeTruthy();
  });
});

describe("signed (lead walk 2026-11-25: Newberry read -0)", () => {
  it("a change that rounds to zero prints 0, never -0 or +0", async () => {
    const { signed } = await import("./PlaceMap");
    expect(signed(-0.3)).toBe("0");
    expect(signed(0.4)).toBe("0");
    expect(signed(-0.6)).toBe("−1");
    expect(signed(2300)).toBe("+2,300");
  });
});

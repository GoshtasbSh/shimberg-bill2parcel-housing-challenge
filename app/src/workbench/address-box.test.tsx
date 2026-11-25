// Tests for the parcel lookup's address box (team lead 2026-11-25: any address, suggestions while typing): a combobox that asks for
// suggestions after a short pause, groups the run's parcels apart from other US addresses, marks addresses outside the run, and is
// driven by the keyboard (arrows, Enter, Escape). Written first by the lead on 2026-11-25.
import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { AddressSuggestion } from "../api/workbench";
import { AddressBox } from "./AddressBox";

const S = (o: Partial<AddressSuggestion>): AddressSuggestion => ({ label: "x", source: "parcel", parcel_id: null, co_no: null, county_fips: null, lat: null, lon: null, ...o });
const LIST: AddressSuggestion[] = [
  S({ label: "2256 MUSEUM RD, GAINESVILLE 32603", source: "parcel", parcel_id: "06460-122-002", co_no: 11, county_fips: "12001" }),
  S({ label: "Corry Village, 620 Corry Circle, Gainesville", source: "geocoder", parcel_id: "06460-123-000", co_no: 11, county_fips: "12001", lat: 29.6, lon: -82.3 }),
  S({ label: "Orlando City Hall, 400 South Orange Avenue", source: "geocoder", county_fips: "12095", lat: 28.5, lon: -81.4 }),
];

beforeEach(() => vi.useFakeTimers());
afterEach(() => vi.useRealTimers());

async function typeIn(text: string, suggest: (q: string) => Promise<AddressSuggestion[]>, onPick = vi.fn()) {
  render(<AddressBox suggest={suggest} onPick={onPick} runCounties={["12001"]} />);
  const box = screen.getByRole("combobox", { name: /Address, parcel ID or city/ });
  fireEvent.change(box, { target: { value: text } });
  await act(async () => {
    vi.advanceTimersByTime(250);
    await Promise.resolve();
  });
  return { box, onPick };
}

describe("AddressBox", () => {
  it("asks once after a short pause and groups run parcels apart from other addresses", async () => {
    const suggest = vi.fn().mockResolvedValue(LIST);
    await typeIn("2256 mu", suggest);
    expect(suggest).toHaveBeenCalledTimes(1);
    expect(suggest).toHaveBeenCalledWith("2256 mu");
    const lb = screen.getByRole("listbox");
    expect(lb.textContent).toMatch(/In this run/);
    expect(lb.textContent).toMatch(/Any US address/);
    expect(screen.getAllByRole("option")).toHaveLength(3);
    expect(screen.getByRole("option", { name: /Orlando City Hall/ }).textContent).toMatch(/outside this run/);
  });

  it("does not ask for less than two characters", async () => {
    const suggest = vi.fn().mockResolvedValue(LIST);
    await typeIn("2", suggest);
    expect(suggest).not.toHaveBeenCalled();
  });

  it("arrow keys move the active option and Enter picks it", async () => {
    const suggest = vi.fn().mockResolvedValue(LIST);
    const { box, onPick } = await typeIn("corry", suggest);
    fireEvent.keyDown(box, { key: "ArrowDown" });
    fireEvent.keyDown(box, { key: "ArrowDown" });
    expect(box.getAttribute("aria-activedescendant")).toBe(screen.getAllByRole("option")[1].id);
    fireEvent.keyDown(box, { key: "Enter" });
    expect(onPick).toHaveBeenCalledWith(LIST[1]);
    expect(screen.queryByRole("listbox")).toBeNull();
  });

  it("Escape closes the list and a click picks", async () => {
    const suggest = vi.fn().mockResolvedValue(LIST);
    const { box, onPick } = await typeIn("2256", suggest);
    fireEvent.keyDown(box, { key: "Escape" });
    expect(screen.queryByRole("listbox")).toBeNull();
    fireEvent.keyDown(box, { key: "ArrowDown" });
    fireEvent.mouseDown(screen.getByRole("option", { name: /MUSEUM RD/ }));
    expect(onPick).toHaveBeenCalledWith(LIST[0]);
  });

  it("says so when nothing matches", async () => {
    const suggest = vi.fn().mockResolvedValue([]);
    await typeIn("zzzz", suggest);
    expect(screen.getByRole("status").textContent).toMatch(/No address matches/);
  });
});

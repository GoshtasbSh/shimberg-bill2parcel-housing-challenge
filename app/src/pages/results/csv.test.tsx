// Tests for Download CSV (D2b county table) and Download county CSV (D3) (RUNBOOK-v3 section 5.0 Actions, owner V28): a client-side
// CSV of exactly the validated rows the page shows, the run_hash in the header, no new numbers and no request. Session V28 made
// them (BN-5) for the results pages Session F3 built.
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "../../App";
import { RESULTS, RESULTS_COUNTY } from "../../content/results";
import type { CountyFigure } from "../../api/figure";
import { countyCsv, figuresCsv, csvCell, saveCsv } from "./csv";
import type { Row } from "./data";

const CAFE = "cafe".repeat(16);
const row = (over: Partial<Row> = {}): Row => ({ fips: "12001", name: "Example County A (synthetic)", tier: "tier_2", backtest: null, median: 120.5, p10: -3, p90: 400, noValue: null, residential: null, proxy: null, ...over });

describe("csv cells and files", () => {
  it("quotes cells with a comma, quote or line break, and writes null as empty", () => {
    expect(csvCell("a,b")).toBe('"a,b"');
    expect(csvCell('say "x"')).toBe('"say ""x"""');
    expect(csvCell("a\nb")).toBe('"a\nb"');
    expect(csvCell(null)).toBe("");
    expect(csvCell(-3)).toBe("-3");
  });
  it("neutralises a leading formula character (spreadsheet injection)", () => {
    expect(csvCell("=1+1")).toBe("'=1+1");
    expect(csvCell("@x")).toBe("'@x");
    expect(csvCell(-3)).toBe("-3");
  });
  // Lead fix 3 after 7c9c6ea: every leading formula character of the guard, each alone (the CR case survived a mutation).
  it.each([
    ["+1", "'+1"],
    ["-1+2", "'-1+2"],
    ["\tx", "'\tx"],
    ["\rx", `"'\rx"`], // the CR also makes the cell quoted (a line break)
    ["x\r", '"x\r"'], // a CR not at the start is quoted, not prefixed
  ])("leading-formula guard: %j -> %j", (cell, want) => {
    expect(csvCell(cell)).toBe(want);
  });
  it("county table CSV: run_hash header line, one line per shown row, the Figure numbers as stored", () => {
    const text = countyCsv([row(), row({ fips: "12003", name: "B, county", median: null, p10: null, p90: null, noValue: "excluded", tier: "excluded" })], CAFE);
    const lines = text.trimEnd().split("\r\n");
    expect(lines[0]).toBe(`# run_hash,${CAFE}`);
    expect(lines[1]).toBe("county,fips,coverage_tier,backtest_pass,median,p10,p90,no_value");
    expect(lines[2]).toBe("Example County A (synthetic),12001,tier_2,,120.5,-3,400,");
    expect(lines[3]).toBe('"B, county",12003,excluded,,,,,excluded');
    expect(lines).toHaveLength(4);
  });
  it("county Figures CSV: one line per Figure of the county unit", () => {
    const f = { county_fips: "12001", side: "today", median: 1, p10: 0, p90: 2, coverage_tier: "tier_1", source_status: "found", stamp: null } as unknown as CountyFigure;
    const lines = figuresCsv("Example County A (synthetic)", [f, { ...f, side: null, median: 5 }], CAFE).trimEnd().split("\r\n");
    expect(lines[0]).toBe(`# run_hash,${CAFE}`);
    expect(lines[1]).toBe("county,fips,side,median,p10,p90,coverage_tier,source_status,stamp");
    expect(lines[2]).toBe("Example County A (synthetic),12001,today,1,0,2,tier_1,found,");
    expect(lines[3]).toBe("Example County A (synthetic),12001,difference,5,0,2,tier_1,found,");
  });
});

describe("download controls on the live pages", () => {
  let saved: Blob[] = [];
  beforeEach(() => {
    saved = [];
    URL.createObjectURL = vi.fn((b: Blob) => {
      saved.push(b);
      return "blob:x";
    }) as typeof URL.createObjectURL;
    URL.revokeObjectURL = vi.fn();
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it("revokes the blob URL after the click returns, never synchronously (Safari can cancel the download)", () => {
    vi.useFakeTimers();
    saveCsv("x.csv", "a\r\n");
    expect(URL.revokeObjectURL).not.toHaveBeenCalled();
    vi.runAllTimers();
    expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:x");
  });

  it("D2b: Download CSV saves the table rows with the run_hash, and makes no request", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch");
    render(<MemoryRouter initialEntries={[`/fl/hb-1/r1?view=table&run_hash=${CAFE}`]}><App /></MemoryRouter>);
    const button = await screen.findByRole("button", { name: RESULTS.downloadCsv }, { timeout: 5000 });
    const before = fetchSpy.mock.calls.length;
    fireEvent.click(button);
    await waitFor(() => expect(saved).toHaveLength(1));
    const text = await saved[0].text();
    expect(text.split("\r\n")[0]).toBe(`# run_hash,${CAFE}`);
    const shown = screen.getAllByRole("row").length - 1; // minus the header row
    expect(text.trimEnd().split("\r\n").length - 2).toBe(shown);
    expect(fetchSpy.mock.calls.length).toBe(before);
  });
  it("D3: Download county CSV saves that county's Figures", async () => {
    render(<MemoryRouter initialEntries={[`/fl/hb-1/r1?geo=county:12001&run_hash=${CAFE}`]}><App /></MemoryRouter>);
    const button = await screen.findByRole("button", { name: RESULTS_COUNTY.downloadCsv }, { timeout: 5000 });
    fireEvent.click(button);
    await waitFor(() => expect(saved).toHaveLength(1));
    const lines = (await saved[0].text()).trimEnd().split("\r\n");
    expect(lines[0]).toBe(`# run_hash,${CAFE}`);
    expect(lines.slice(2).every((l) => l.includes(",12001,"))).toBe(true);
    expect(lines.length).toBeGreaterThan(2);
  });
});

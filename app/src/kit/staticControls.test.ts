// Tests for the DC-18 static-site control check (A2-M12 item 7, A2-M13): planted method, interval or statistic pickers and run controls are found;
// navigation links, the chart table toggle and the county listbox are not. Session V30 (B5) made them; the markup here is test data.
import { describe, expect, it } from "vitest";
import { forbiddenControls } from "./staticControls";

function doc(html: string): Document {
  const d = document.implementation.createHTMLDocument("t");
  d.body.innerHTML = html;
  return d;
}

describe("forbiddenControls (DC-18)", () => {
  it("a clean public page passes", () => {
    const d = doc(`
      <a href="/methods">Methods used</a>
      <a href="/fl/hb/r/reproduce">Reproduce this run</a>
      <button aria-pressed="false">Show as table</button>
      <div role="listbox" aria-label="Counties"><div role="option">Alachua</div></div>
      <button>Copy sentence</button>
      <p>80% simulation interval: the middle 80 percent of simulated outcomes</p>`);
    expect(forbiddenControls(d)).toEqual([]);
  });

  it.each([
    ["any select", `<label for="s">County</label><select id="s"><option>A</option></select>`],
    ["a method radio", `<div role="radiogroup"><input type="radio" aria-label="Method: mnl"></div>`],
    ["an interval picker", `<label>Interval <input type="range"></label>`],
    ["a statistic switch", `<button role="switch" aria-checked="false">Show mean statistic</button>`],
    ["a percentile combobox", `<div role="combobox" aria-label="Percentile">p50</div>`],
    ["a run button", `<button>Run model</button>`],
    ["a re-run button", `<button type="button">Re-run</button>`],
    ["a submit run", `<input type="submit" value="Start a run">`],
    ["a simulate button by aria-label", `<div role="button" aria-label="Simulate again"></div>`],
    ["a confidence level range in a label", `<label>Confidence level <input type="range"></label>`],
    ["a confidence level radiogroup", `<div role="radiogroup" aria-label="Confidence level"><div role="radio" aria-checked="true">90</div></div>`],
    ["a confidence level combobox", `<div role="combobox" aria-label="Confidence level">90</div>`],
    ["an interval disclosure button", `<button aria-expanded="false">Interval</button>`],
    ["a statistic slider", `<div role="slider" aria-label="Statistic" aria-valuenow="50"></div>`],
    ["a labelledby method tab", `<span id="m">Method</span><div role="tab" aria-labelledby="m"></div>`],
  ])("finds %s", (_n, html) => {
    expect(forbiddenControls(doc(html)).length).toBeGreaterThan(0);
  });

  it("an option is judged by its listbox's name: a county listbox whose options describe their interval passes; an Interval listbox fails", () => {
    const counties = doc(`<svg><g role="listbox" aria-label="Counties"><path role="option" aria-label="County A; interval, 8 in 10 futures: +806 to +2,954"></path></g></svg>`);
    expect(forbiddenControls(counties)).toEqual([]);
    const picker = doc(`<div role="listbox" aria-label="Interval"><div role="option">80%</div></div>`);
    expect(forbiddenControls(picker).length).toBeGreaterThan(0);
  });

  it("names each finding so a failure is readable", () => {
    expect(forbiddenControls(doc(`<button>Run model</button>`))).toEqual(["run control: button \"Run model\""]);
  });
});

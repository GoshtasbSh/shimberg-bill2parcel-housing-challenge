// Tests for the question setup on the Draft rules page (team lead approval 2026-11-25, Figma W2a and W2c): the cited questions in topics
// a topic opened to its questions and sources, the user's own questions, and after a draft what each topic found. Team lead 2026-11-25:
// every topic is asked by default and the user may switch topics off; the catch-all is always asked. Written first by the lead.
import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import type { CompileLog, ProjectQuestions, QuestionList } from "../api/workbench";
import { QuestionSetup, customId, topicResults } from "./QuestionSetup";

const q = (id: string, fields: string[] = []) => ({
  id, dimension: id, ask: `Ask ${id}?`, fields, cites: [{ source: "nza", title: "National Zoning Atlas", url: "https://example.org", item: `item ${id}`, locator: "p. 1" }],
});
const LIST: QuestionList = {
  version: "1", catch_all: "Does this piece hold any rule?", custom_max: 10,
  topics: [
    { id: "parking", name: "Parking and transit", questions: [q("parking", ["parking_min_per_unit", "adu_parking_spaces"]), q("transit_oriented", ["transit_distance_m"])] },
    { id: "adu", name: "Accessory dwelling units", questions: [q("accessory_dwellings", ["adu_allowed_by_right"])] },
    { id: "form", name: "Density, height and lot", questions: [q("height", ["height_max_stories"])] },
  ],
} as unknown as QuestionList;
const EMPTY: ProjectQuestions = { skipped: [], custom: [] };
const P1 = "Section 1, 163.31771(3)(c)";
const P2 = "Section 1, 163.31771(3)";
const LOG = {
  status: "ok", pieces: 2,
  questions: [{ id: "parking", dimension: "Parking" }, { id: "custom_owner", dimension: "Your question: Owner?" }],
  coverage_table: {
    [P1]: { parking: "rules", transit_oriented: "none", accessory_dwellings: "none", height: "none", custom_owner: "none", no_question_fits: "rules" },
    [P2]: { parking: "none", transit_oriented: "none", accessory_dwellings: "rules", height: "none", custom_owner: "rules", no_question_fits: "none" },
  },
} as unknown as CompileLog;

describe("QuestionSetup before a draft", () => {
  it("asks every topic by default and switching one off skips all its questions", () => {
    const onChange = vi.fn();
    render(<QuestionSetup list={LIST} setup={EMPTY} log={null} editable onChange={onChange} />);
    const tile = screen.getByRole("group", { name: "Parking and transit" });
    expect(tile.textContent).toMatch(/2 questions/);
    const ask = within(tile).getByRole("checkbox", { name: /Ask Parking and transit/ }) as HTMLInputElement;
    expect(ask.checked).toBe(true);
    fireEvent.click(ask);
    expect(onChange).toHaveBeenCalledWith({ skipped: ["parking", "transit_oriented"], custom: [] });
    expect(screen.getByText(/All 3 topics are asked/)).toBeTruthy();
  });

  it("a skipped topic says so, warns, and Ask all turns every topic back on", () => {
    const onChange = vi.fn();
    render(<QuestionSetup list={LIST} setup={{ skipped: ["accessory_dwellings"], custom: [] }} log={null} editable onChange={onChange} />);
    const ask = screen.getByRole("checkbox", { name: /Ask Accessory dwelling units/ }) as HTMLInputElement;
    expect(ask.checked).toBe(false);
    expect(screen.getByRole("group", { name: "Accessory dwelling units" }).textContent).toMatch(/Not asked/);
    expect(screen.getByText(/Skipping 1 topic/)).toBeTruthy();
    fireEvent.click(ask);
    expect(onChange).toHaveBeenCalledWith({ skipped: [], custom: [] });
    fireEvent.click(screen.getByRole("button", { name: "Ask all" }));
    expect(onChange).toHaveBeenLastCalledWith({ skipped: [], custom: [] });
  });

  it("the last asked topic cannot be switched off", () => {
    render(<QuestionSetup list={LIST} setup={{ skipped: ["parking", "transit_oriented", "accessory_dwellings"], custom: [] }} log={null} editable onChange={vi.fn()} />);
    expect((screen.getByRole("checkbox", { name: /Ask Density, height and lot/ }) as HTMLInputElement).disabled).toBe(true);
  });

  it("opens a topic to its questions and their cited sources", () => {
    render(<QuestionSetup list={LIST} setup={EMPTY} log={null} editable onChange={vi.fn()} />);
    fireEvent.click(screen.getByRole("button", { name: /Show questions: Parking and transit/ }));
    expect(screen.getByText("Ask transit_oriented?")).toBeTruthy();
    expect(screen.getAllByText(/National Zoning Atlas · item parking · p. 1/).length).toBeGreaterThan(0);
  });

  it("adds an own question with its answer type and optional engine field", () => {
    const onChange = vi.fn();
    render(<QuestionSetup list={LIST} setup={EMPTY} log={null} editable onChange={onChange} />);
    fireEvent.change(screen.getByLabelText("Your question"), { target: { value: "Does the bill stop owner occupancy rules?" } });
    fireEvent.click(screen.getByRole("radio", { name: "Number" }));
    fireEvent.change(screen.getByLabelText("Engine field (optional)"), { target: { value: "adu_parking_spaces" } });
    fireEvent.click(screen.getByRole("button", { name: "Add question" }));
    expect(onChange).toHaveBeenCalledWith({
      skipped: [],
      custom: [{ id: "custom_does_the_bill_stop_owner_occupancy_rules", ask: "Does the bill stop owner occupancy rules?", answer: "number", field: "adu_parking_spaces" }],
    });
  });

  it("marks an own question without a field as not modelled, and removes it", () => {
    const onChange = vi.fn();
    const setup = { skipped: [], custom: [{ id: "custom_owner", ask: "Owner?", answer: "yes_no" as const, field: null }] };
    render(<QuestionSetup list={LIST} setup={setup} log={null} editable onChange={onChange} />);
    const card = screen.getByRole("listitem", { name: "Owner?" });
    expect(card.textContent).toMatch(/Not modelled/);
    fireEvent.click(within(card).getByRole("button", { name: /Remove/ }));
    expect(onChange).toHaveBeenCalledWith({ skipped: [], custom: [] });
  });

  it("refuses an empty question and a full list", () => {
    const onChange = vi.fn();
    const full = { skipped: [], custom: Array.from({ length: 10 }, (_, n) => ({ id: `custom_q${n}`, ask: `Q${n}?`, answer: "text" as const, field: null })) };
    render(<QuestionSetup list={LIST} setup={full} log={null} editable onChange={onChange} />);
    expect((screen.getByRole("button", { name: "Add question" }) as HTMLButtonElement).disabled).toBe(true);
  });
});

describe("QuestionSetup after a draft", () => {
  it("shows what each topic found, the pieces no question fits, and own-question results", () => {
    const setup = { skipped: ["height"], custom: [{ id: "custom_owner", ask: "Owner?", answer: "yes_no" as const, field: null }] };
    render(<QuestionSetup list={LIST} setup={setup} log={LOG} editable onChange={vi.fn()} />);
    expect(screen.getByRole("group", { name: "Parking and transit" }).textContent).toMatch(/Rules in 1 piece/);
    expect(screen.getByRole("group", { name: "Accessory dwelling units" }).textContent).toMatch(/Rules in 1 piece/);
    expect(screen.getByRole("group", { name: "Density, height and lot" }).textContent).toMatch(/Not asked/);
    expect(screen.getByText(/1 piece fits no question/)).toBeTruthy();
    expect(screen.getByRole("listitem", { name: "Owner?" }).textContent).toMatch(/Rules in 1 piece/);
  });

  it("counts pieces per topic", () => {
    const r = topicResults(LIST, LOG);
    expect(r.parking).toBe(1);
    expect(r.adu).toBe(1);
    expect(r.form).toBe(0);
  });
});

describe("helpers", () => {
  it("makes a stable custom id from the question words", () => {
    expect(customId("Does the bill  stop owner-occupancy?", [])).toBe("custom_does_the_bill_stop_owner_occupancy");
    expect(customId("Owner?", ["custom_owner"])).toBe("custom_owner_2");
  });

});

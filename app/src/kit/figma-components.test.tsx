// Unit tests for the Figma page-04 components and the frame-level pieces (RUNBOOK-v3 F1 WP2): figmaKey -> data-figma-key, the
// Figma kinds and sizes, token-only styling and accessible names. Session F1 made it; the pixel match itself is the component gate (e2e/figma).
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Card, Dialog } from "./Card";
import { Button } from "./Controls";
import { RangeBar } from "./DataTable";
import { ClauseQuote, TraceChain } from "./Evidence";
import { FuturesStrip } from "./FuturesStrip";
import { Brand, Seal, SourceMarker, TierChip } from "./Marks";
import { Stamp, STAMP_KINDS } from "./Stamp";

const css = readFileSync(join(process.cwd(), "src/kit/components.css"), "utf8");
const sheet = readFileSync(join(process.cwd(), "src/kit/Sheet.tsx"), "utf8");

describe("figmaKey", () => {
  it("every page-04 component renders its figmaKey as data-figma-key and never invents one", () => {
    const { container } = render(
      <>
        <Button variant="primary" figmaKey="f/Button[0]">Go</Button>
        <Stamp kind="passed" figmaKey="f/Stamp[0]">found</Stamp>
        <TierChip tier="1" figmaKey="f/Tier chip[0]">Tier 1</TierChip>
        <SourceMarker n={1} figmaKey="f/Source marker[0]" />
        <Seal overline="o" status="s" detail="d" figmaKey="f/Seal (run check)[0]" />
        <Brand figmaKey="f/Brand[0]" />
        <FuturesStrip figmaKey="f/Futures strip (20 dots)[0]" />
        <RangeBar min={0} p10={1} median={2} p90={3} max={4} figmaKey="f/Range bar[0]" />
        <ClauseQuote section="§ 1" source="src" quote="q" review="r" figmaKey="f/Clause quote[0]" />
        <TraceChain steps={[{ label: "Clause", value: "a", icon: "quote" }]} figmaKey="f/Trace chain[0]" />
      </>,
    );
    const keys = [...container.querySelectorAll("[data-figma-key]")].map((e) => e.getAttribute("data-figma-key"));
    for (const k of ["f/Button[0]", "f/Stamp[0]", "f/Stamp[0]/Label[0]", "f/Tier chip[0]", "f/Tier chip[0]/Label[0]", "f/Source marker[0]", "f/Source marker[0]/N[0]", "f/Seal (run check)[0]", "f/Seal (run check)[0]/Frame[1]/Status[0]", "f/Brand[0]", "f/Futures strip (20 dots)[0]", "f/Range bar[0]", "f/Clause quote[0]", "f/Clause quote[0]/Frame[1]/Quote[0]", "f/Trace chain[0]"]) expect(keys, k).toContain(k);
    expect(keys.every((k) => k?.startsWith("f/"))).toBe(true);
    const bare = render(<Stamp kind="proxy">PROXY</Stamp>);
    expect(bare.container.querySelector("[data-figma-key]")).toBeNull();
  });
});

describe("Button (Figma Kind x Size)", () => {
  it("maps kind and size to classes; the old tertiary variant is the Ghost kind", () => {
    render(
      <>
        <Button kind="secondary" size="m">A</Button>
        <Button variant="tertiary">B</Button>
        <Button kind="ghost">C</Button>
      </>,
    );
    expect(screen.getByRole("button", { name: "A" }).className).toBe("btn secondary m");
    expect(screen.getByRole("button", { name: "B" }).className).toBe("btn tertiary");
    expect(screen.getByRole("button", { name: "C" }).className).toBe("btn ghost");
  });
});

describe("Stamp (visual only; logic: V30)", () => {
  it("has the six Figma kinds, each with its own icon, and dashed lines only on the three Figma draws dashed", () => {
    expect(STAMP_KINDS).toEqual(["not-passed", "passed", "not-backtested", "estimate", "proxy", "illustrative"]);
    const { container } = render(<>{STAMP_KINDS.map((k) => <Stamp key={k} kind={k}>{k}</Stamp>)}</>);
    const stamps = [...container.querySelectorAll(".stamp")];
    expect(stamps.map((s) => s.classList.contains("dashed"))).toEqual([false, false, true, false, true, true]);
    expect(new Set(stamps.map((s) => s.querySelector("svg")?.innerHTML)).size).toBe(6);
  });
});

describe("marks", () => {
  it("tier chip swatch follows the tier; the label carries the meaning, never colour alone", () => {
    const { container } = render(<TierChip tier="excluded">Excluded</TierChip>);
    expect(container.querySelector(".tierchip.t-excluded i")).not.toBeNull();
    expect(container.textContent).toBe("Excluded");
  });
  it("source marker announces its number as a source reference", () => {
    render(<SourceMarker n={3} />);
    expect(screen.getByText("3").closest(".srcmark")?.getAttribute("aria-label")).toBe("Source 3");
  });
  it("seal shows overline, status and detail as text", () => {
    render(<Seal overline="check" status="Baseline status" detail="detail line" />);
    expect(screen.getByText("Baseline status")).toBeInTheDocument();
    expect(screen.getByText("detail line")).toBeInTheDocument();
  });
});

describe("futures strip, range bar", () => {
  it("draws 20 dots by default and labels the plot", () => {
    const { container } = render(<FuturesStrip />);
    expect(container.querySelectorAll(".f-dot")).toHaveLength(20);
    expect(container.querySelector("[role='img']")?.getAttribute("aria-label")).toMatch(/20 futures/);
  });
  it("range bar draws track, p10 to p90 bar and median from tokens only", () => {
    const { container } = render(<RangeBar min={0} p10={20} median={43} p90={75} max={100} width={240} height={16} />);
    const svg = container.querySelector("svg.rb") as SVGElement;
    expect(svg.getAttribute("width")).toBe("240");
    expect(container.querySelector(".rb-bar")?.getAttribute("x")).toBe("20%");
    expect(container.querySelector(".rb-bar")?.getAttribute("width")).toBe("55%");
    expect(svg.outerHTML).not.toMatch(/#[0-9a-f]{3,6}\b/i);
  });
});

describe("evidence", () => {
  it("clause quote keeps the quote as a blockquote with its section and review line", () => {
    const { container } = render(<ClauseQuote section="§ 9" source="Bill, lines 1 to 2" quote="“Quoted text.”" review="Verbatim quote found" />);
    expect(container.querySelector("blockquote")?.textContent).toBe("“Quoted text.”");
    expect(screen.getByText("§ 9")).toBeInTheDocument();
  });
  it("trace chain is an ordered list of steps; the last step is the figure", () => {
    const steps = [{ label: "Clause", value: "a", icon: "quote" as const }, { label: "Rule", value: "b", icon: "file-text" as const }, { label: "Figure", value: "c", icon: "chart" as const }];
    const { container } = render(<TraceChain steps={steps} />);
    const boxes = container.querySelectorAll("ol > li > .trace-step");
    expect(boxes).toHaveLength(3);
    expect([...boxes].map((b) => b.classList.contains("end"))).toEqual([false, false, true]);
  });
});

describe("frame-level pieces (no page-04 PNG)", () => {
  it("card is a surface; dialog is a labelled modal dialog", () => {
    render(<><Card>body</Card><Dialog title="Confirm" open onClose={() => undefined}>text</Dialog></>);
    expect(screen.getByText("body").closest(".card")).not.toBeNull();
    const d = screen.getByRole("dialog", { name: "Confirm" });
    expect(d.getAttribute("aria-modal")).toBe("true");
  });
  it("sheet uses the elevation-3 sheet shadow, not elevation-2", () => {
    expect(sheet).toContain("var(--elevation-3-sheet)");
    expect(sheet).not.toContain('boxShadow: "var(--shadow)"');
  });
  it("component CSS uses tokens only", () => {
    expect(css).not.toMatch(/#[0-9a-fA-F]{3,8}\b/);
  });
});

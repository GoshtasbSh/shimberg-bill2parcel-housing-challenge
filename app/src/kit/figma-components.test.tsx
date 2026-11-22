// Unit tests for the Figma page-04 components and the frame-level pieces (RUNBOOK-v3 F1 WP2): figmaKey -> data-figma-key, the
// Figma kinds and sizes, token-only styling and accessible names. Session F1 made it; the pixel match itself is the component gate (e2e/figma).
// The F1 resume run added the fractional stroke (B1 stamp, B2 seal) and trace-step radius (B3) cases; F1 resume 3 the Figma REST
// corner radii of every page-04 component (R1) and the trace end-step border token (R2); resume run 9 the trace label token (U1).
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
const tokensCss = readFileSync(join(process.cwd(), "src/kit/tokens.css"), "utf8");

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
  it("a scaled strip sets the labels 1 px lower (F2r: Chrome's whole-pixel baseline at 8.64 and 10.32 px), an unscaled strip none", () => {
    const labels = (c: HTMLElement) => [...c.querySelectorAll<HTMLElement>("[data-figma-key]")].filter((e) => /\/(0|T|8 in 10 futures)\[0\]$/.test(e.dataset.figmaKey ?? ""));
    for (const scale of [0.72, 0.86]) {
      const { container, unmount } = render(<FuturesStrip figmaKey="f/Futures strip (20 dots)[0]" scale={scale} />);
      const ls = labels(container);
      expect(ls).toHaveLength(3);
      for (const l of ls) expect(l.style.paddingTop).toBe("1px");
      unmount();
    }
    const { container } = render(<FuturesStrip figmaKey="f/Futures strip (20 dots)[0]" />);
    for (const l of labels(container)) expect(l.style.paddingTop).toBe("");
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

/** The declarations of the first CSS rule whose selector is exactly sel. */
function rule(sel: string, from: string = css): string {
  const m = new RegExp(`(?:^|\\})${sel.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}\\{([^}]*)\\}`, "m").exec(from);
  return m ? m[1] : "";
}

describe("fractional Figma strokes and radii (B1, B2, B3)", () => {
  it("B1: every stamp draws its edge as an SVG rect with the 1.25 px inside stroke the page-04 PNGs show; dashed kinds fill the full box under a clipped dash", () => {
    // Truth: on all 12 stamp PNGs the pixel just inside the edge is a 25% blend of stroke over fill (e.g. 213 between 142 and 237).
    const { container } = render(<>{STAMP_KINDS.map((k) => <Stamp key={k} kind={k}>{k}</Stamp>)}</>);
    for (const s of container.querySelectorAll(".stamp")) {
      const edge = s.querySelector("svg.edge");
      expect(edge?.getAttribute("aria-hidden")).toBe("true");
      expect(edge?.querySelector("rect")).not.toBeNull();
      expect(s.firstElementChild?.tagName.toLowerCase()).toBe("svg");
      expect(s.firstElementChild).not.toBe(edge);
    }
    expect(rule(".stamp")).toMatch(/border:0\b|border:none/);
    expect(rule(".stamp .edge rect")).toMatch(/stroke-width:1\.25px/);
    expect(rule(".stamp .edge rect")).toMatch(/rx:5\.375px/);
    // Dashed kinds (dashed-stamp fix run): the fill reaches the outer box under the gaps and one rounded clip anti-aliases the outer edge.
    expect(rule(".stamp.dashed .edge")).toMatch(/clip-path:inset\(0 round 6px\);opacity:\.999/);
    expect(rule(".stamp.dashed .edge .bg")).toMatch(/fill:var\(--fill\)/);
    expect(rule(".stamp.dashed .edge .line")).toMatch(/stroke-width:2\.5px/);
    expect(rule(".stamp.dashed .edge .line")).toMatch(/fill:none/);
    for (const k of ["not-backtested", "proxy", "illustrative"] as const) {
      const { container: c } = render(<Stamp kind={k}>{k}</Stamp>);
      expect(c.querySelectorAll(".stamp svg.edge rect.bg, .stamp svg.edge rect.line").length).toBe(2);
    }
  });
  it("B2: the seal draws its 1.5 px ink edge as an SVG rect (the PNG's inner edge pixel is a 50% blend)", () => {
    const { container } = render(<Seal overline="o" status="s" detail="d" />);
    expect(container.querySelector(".seal > svg.edge rect")).not.toBeNull();
    expect(rule(".seal")).toMatch(/border:0\b|border:none/);
    expect(rule(".seal .edge rect")).toMatch(/stroke-width:1\.5px/);
    expect(rule(".seal .edge rect")).toMatch(/rx:9\.25px/);
  });
  it("R1: every page-04 corner radius is the Figma REST cornerRadius (page_11-2.json), checked on the PNG corner alpha profiles", () => {
    // [selector, sheet, Figma radius px]: Stamp 6, Button 10, Tier chip 6 (swatch 3), Seal 10, Clause quote 12 (section chip 6, rule 2),
    // Trace step 10. The PNG corners fit r = sqrt(missing alpha / (1 - pi / 4)) at 5.96, 10.02, 5.96, 10.01, 11.96 and 10.01 px.
    for (const [sel, from, r] of [[".stamp", css, 6], [".btn", tokensCss, 10], [".tierchip", css, 6], [".tierchip i", css, 3], [".seal", css, 10], [".clause", css, 12], [".clause-sec", css, 6], [".clause-rule", css, 2], [".trace-step", css, 10]] as const)
      expect(rule(sel, from), `${sel} border-radius`).toMatch(new RegExp(`border-radius:${r}px`));
    // SVG edges: the stroke is inside the box, so the rect (on the stroke centre) has rx = outer radius - stroke / 2.
    expect(rule(".stamp .edge rect")).toMatch(/rx:5\.375px/); // 6 - 1.25 / 2
    expect(rule(".seal .edge rect")).toMatch(/rx:9\.25px/); // 10 - 1.5 / 2
    expect(rule(".stamp.dashed .edge .line")).toMatch(/rx:6px/); // the dashed line runs on the outer edge
    expect(rule(".stamp.dashed .edge")).toMatch(/round 6px/);
  });
  it("R2: the trace-chain end step border binds accent/text, as the Figma node does", () => {
    expect(rule(".trace-step.end")).toMatch(/border-color:var\(--accent-text\)/);
  });
  it("U1: the trace-chain step labels (CLAUSE, RULE, ENGINE, FIGURE) bind text/tertiary, as the Figma TEXT nodes do (found by the BUG T colour check)", () => {
    expect(rule(".trace-lab")).toMatch(/color:var\(--text-tertiary\)/);
  });
  it("source marker digits use Inter's default figures: the Figma text style has no tnum feature (F1 resume 4, +1.47 px advance)", () => {
    expect(rule(".srcmark")).not.toMatch(/tabular-nums|font-feature-settings/);
  });
});

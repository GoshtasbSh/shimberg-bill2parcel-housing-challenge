// The Spec "Focus states (keyboard)" frame as a gallery state for the FIGMA PIXEL GATE: /gallery?figma-state=focus-all in the Vite mode figma.
// Session F1 made it (WP3, TN-2 option b): every specimen carries data-focus-specimen, so the ring is drawn on all five at once.
// WP2 built the five specimens from the page-04 components (Button L x3, Stamp, link). The heading is a data field of the design fixture;
// the other strings are copy (fixtures:design tags them copy), so they are literals here.
import { Button } from "../kit/Controls";
import { Stamp } from "../kit/Stamp";
import { laterNodes } from "../fixtures/laterField";
import { designFixture } from "../fixtures/source";

const F = "spec-focus-states";

/** The Figma frame that carries the ring stroke: the control plus 5 px (3 px gap + 2 px ring) on every side. */
function Ring({ k, children }: { k: string; children: React.ReactNode }): React.JSX.Element {
  return (
    <div data-figma-key={k} style={{ padding: 5, display: "inline-flex", flex: "none" }}>
      {children}
    </div>
  );
}

export default function SpecFocusStates(): React.JSX.Element {
  // Since V09 the heading is a later field (no Figure key), so it is looked up there by its node when the fixture data lacks it.
  const isHeading = (d: { key: string }) => d.key.split("/").length === 2;
  const heading = designFixture(F)?.data.find(isHeading) ?? laterNodes(F).find(isHeading);
  const label = ["Read the Housing Impact Note", "Compare scenarios", "Why this number"];
  const note = "Badges open their gloss on Enter; Escape closes; focus returns to the badge.";
  const button = (i: number, kind: "primary" | "secondary" | "ghost") => (
    <Ring k={`${F}/Frame[0]/Frame[${i}]`}>
      <Button kind={kind} data-focus-specimen="" figmaKey={`${F}/Frame[0]/Frame[${i}]/Button[0]`}>
        <span data-figma-key={`${F}/Frame[0]/Frame[${i}]/Button[0]/Label[0]`}>{label[i]}</span>
      </Button>
    </Ring>
  );
  return (
    <main data-figma-key={F} style={{ width: 900, padding: 32, background: "var(--bg-canvas)", color: "var(--text-primary)" }}>
      {heading ? <h1 className="t-heading-h3" data-figma-key={heading.key} style={{ margin: 0 }}>{heading.value}</h1> : null}
      <div data-figma-key={`${F}/Frame[0]`} style={{ display: "flex", width: "fit-content", gap: 28, marginTop: 16 }}>
        {button(0, "primary")}
        {button(1, "secondary")}
        {button(2, "ghost")}
      </div>
      <div data-figma-key={`${F}/Frame[1]`} style={{ display: "flex", width: "fit-content", alignItems: "center", gap: 28, marginTop: 16 }}>
        <Ring k={`${F}/Frame[1]/Frame[0]`}>
          <Stamp kind="not-passed" tabIndex={0} role="button" data-focus-specimen="" figmaKey={`${F}/Frame[1]/Frame[0]/Stamp[0]`}>Baseline: backtest not passed</Stamp>
        </Ring>
        <Ring k={`${F}/Frame[1]/Frame[1]`}>
          <a href="#florida-results" className="t-body-small-strong" data-focus-specimen="" style={{ display: "inline-block", padding: "5px 9px", borderRadius: 4, color: "var(--accent-text)", textDecoration: "none" }}>
            <span data-figma-key={`${F}/Frame[1]/Frame[1]/Florida results[0]`}>Florida results</span>
          </a>
        </Ring>
      </div>
      <p className="t-label-caption" data-figma-key={`${F}/${note}[0]`} style={{ marginTop: 16, color: "var(--text-tertiary)" }}>{note}</p>
    </main>
  );
}

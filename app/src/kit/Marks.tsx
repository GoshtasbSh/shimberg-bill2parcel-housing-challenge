// Small Figma page-04 marks: the Tier chip (Tier 1, 2, 3, Excluded), the numbered Source marker, the Seal (run check) and the Brand.
// Session F1 made it (WP2), visual only: the words always carry the meaning, the colour never does it alone.
// The F1 resume run (B2) draws the seal's 1.5 px edge as an SVG rect (components.css .seal .edge). Session F2 (WP1, add-only) keys the
// three Brand dots (Frame[0]/Ellipse[i]) for the frame coverage check and imports its icon file directly; nothing renders differently.
import { fk, type FigmaKeyed } from "./figmaKey";
import { IconCircleSlash } from "./figma-icons/circle-slash";

export type Tier = "1" | "2" | "3" | "excluded";

export function TierChip({ tier, children, figmaKey }: FigmaKeyed & { tier: Tier; children: React.ReactNode }): React.JSX.Element {
  return (
    <span className={`tierchip t-${tier}`} {...fk(figmaKey)}>
      <i aria-hidden="true" {...fk(figmaKey, "Rectangle[0]")} />
      <span {...fk(figmaKey, "Label[0]")}>{children}</span>
    </span>
  );
}

export function SourceMarker({ n, figmaKey }: FigmaKeyed & { n: number }): React.JSX.Element {
  return (
    <span className="srcmark" role="img" aria-label={`Source ${n}`} {...fk(figmaKey)}>
      <span aria-hidden="true" {...fk(figmaKey, "N[0]")}>{n}</span>
    </span>
  );
}

/** detail is optional (Session F2 WP2, add-only): when it is left out the detail line is not rendered; every existing caller passes it. */
type SealProps = FigmaKeyed & { overline: string; status: string; detail?: string; icon?: React.ComponentType<{ size?: number }> };

/** The run-check seal: a dotted disc with the status icon, then overline, status and detail. */
export function Seal({ overline, status, detail, icon: Glyph = IconCircleSlash, figmaKey }: SealProps): React.JSX.Element {
  return (
    <div className="seal" {...fk(figmaKey)}>
      <span className="seal-disc" aria-hidden="true" style={{ position: "relative" }} {...fk(figmaKey, "Frame[0]")}>
        <svg width="40" height="40" viewBox="0 0 40 40" style={{ position: "absolute", inset: 0 }}>
          <circle cx="20" cy="20" r="19.25" strokeWidth="1.5" strokeDasharray="1.5 1.5" />
        </svg>
        <span style={{ position: "absolute", left: 10, top: 10, display: "flex" }}><Glyph size={20} /></span>
      </span>
      <div className="seal-text" {...fk(figmaKey, "Frame[1]")}>
        <span className="seal-over" {...fk(figmaKey, "Frame[1]/Overline[0]")}>{overline}</span>
        <span className="seal-status" {...fk(figmaKey, "Frame[1]/Status[0]")}>{status}</span>
        {detail === undefined ? null : <span className="seal-detail" {...fk(figmaKey, "Frame[1]/Detail[0]")}>{detail}</span>}
      </div>
      <svg className="edge" aria-hidden="true" focusable="false"><rect /></svg>
    </div>
  );
}

/** The Bill2Parcel word mark with its three dots; "2" takes the accent. */
export function Brand({ figmaKey }: FigmaKeyed): React.JSX.Element {
  return (
    <span className="brand" {...fk(figmaKey)}>
      <span className="brand-dots" aria-hidden="true" {...fk(figmaKey, "Frame[0]")}><i {...fk(figmaKey, "Frame[0]/Ellipse[0]")} /><i {...fk(figmaKey, "Frame[0]/Ellipse[1]")} /><i {...fk(figmaKey, "Frame[0]/Ellipse[2]")} /></span>
      <span className="brand-word" {...fk(figmaKey, "Bill2Parcel[0]")}>Bill<b>2</b>Parcel</span>
    </span>
  );
}

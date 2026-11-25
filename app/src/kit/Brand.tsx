// The Bill2Parcel word mark (Figma page 04), moved out of Marks.tsx by Session V27 so the first route loads it without the
// Tier chip, Source marker and Seal that only lazy pages use. Marks.tsx re-exports it; nothing renders differently.
// Team lead 2026-11-25: the live app shows the final logo mark (design-concepts/bill2parcel-final, cropped to a 64 px transparent PNG)
// with the name as live text, so it stays sharp and readable in light and dark themes; variant "mark" is the mark alone (tight bars).
// The figma mode keeps the design's three dots, so the frames it is checked against are unchanged.
import mark from "../assets/brand/mark-64.png";
import { fk, type FigmaKeyed } from "./figmaKey";

const FIGMA_MODE = import.meta.env.MODE === "figma";

/** The Bill2Parcel brand: the logo mark and the word mark ("2" takes the accent), or the mark alone. */
export function Brand({ figmaKey, variant = "full" }: FigmaKeyed & { variant?: "full" | "mark" }): React.JSX.Element {
  if (!FIGMA_MODE) {
    return variant === "mark" ? (
      <span className="brand" {...fk(figmaKey)}>
        <img className="brand-mark" src={mark} width={28} height={28} alt="Bill2Parcel" />
      </span>
    ) : (
      <span className="brand" {...fk(figmaKey)}>
        <img className="brand-mark" src={mark} width={28} height={28} alt="" />
        <span className="brand-word">Bill<b>2</b>Parcel</span>
      </span>
    );
  }
  return (
    <span className="brand" {...fk(figmaKey)}>
      <span className="brand-dots" aria-hidden="true" {...fk(figmaKey, "Frame[0]")}><i {...fk(figmaKey, "Frame[0]/Ellipse[0]")} /><i {...fk(figmaKey, "Frame[0]/Ellipse[1]")} /><i {...fk(figmaKey, "Frame[0]/Ellipse[2]")} /></span>
      <span className="brand-word" {...fk(figmaKey, "Bill2Parcel[0]")}>Bill<b>2</b>Parcel</span>
    </span>
  );
}

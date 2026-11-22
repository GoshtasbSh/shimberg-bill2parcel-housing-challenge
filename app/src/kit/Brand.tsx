// The Bill2Parcel word mark (Figma page 04), moved out of Marks.tsx by Session V27 so the first route loads it without the
// Tier chip, Source marker and Seal that only lazy pages use. Marks.tsx re-exports it; nothing renders differently.
import { fk, type FigmaKeyed } from "./figmaKey";

/** The Bill2Parcel word mark with its three dots; "2" takes the accent. */
export function Brand({ figmaKey }: FigmaKeyed): React.JSX.Element {
  return (
    <span className="brand" {...fk(figmaKey)}>
      <span className="brand-dots" aria-hidden="true" {...fk(figmaKey, "Frame[0]")}><i {...fk(figmaKey, "Frame[0]/Ellipse[0]")} /><i {...fk(figmaKey, "Frame[0]/Ellipse[1]")} /><i {...fk(figmaKey, "Frame[0]/Ellipse[2]")} /></span>
      <span className="brand-word" {...fk(figmaKey, "Bill2Parcel[0]")}>Bill<b>2</b>Parcel</span>
    </span>
  );
}

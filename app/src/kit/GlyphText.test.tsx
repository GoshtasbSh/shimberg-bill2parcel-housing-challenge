// Tests for GlyphText (decision D5): the four uncovered glyphs render as the mapped generated icons, hidden from assistive tech, with
// a visually hidden word so the accessible text still reads; other text is untouched. Session F1 made it (resume run).
import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { GlyphText } from "./GlyphText";

describe("GlyphText", () => {
  it("replaces each mapped glyph with its icon and keeps no raw glyph in the DOM", () => {
    const { container } = render(<p><GlyphText text={"Open the note → then ↗ ⌘K ▸ more"} /></p>);
    const icons = container.querySelectorAll("svg[aria-hidden='true']");
    expect(icons).toHaveLength(4);
    expect(container.textContent).not.toMatch(/[→↗⌘▸]/);
    expect(container.querySelectorAll("[data-glyph]").length).toBe(4);
    expect([...container.querySelectorAll("[data-glyph]")].map((e) => e.getAttribute("data-glyph"))).toEqual(["2192", "2197", "2318", "25b8"]);
  });
  it("leaves text without the glyphs as plain text", () => {
    const { container } = render(<p><GlyphText text="No glyph here" /></p>);
    expect(container.innerHTML).toBe("<p>No glyph here</p>");
  });
  it("gives a meaningful glyph an accessible word when asked (label), decorative by default", () => {
    const { container } = render(<p><GlyphText text={"⌘K"} labels={{ 0x2318: "Command" }} /></p>);
    expect(container.querySelector(".sr")?.textContent).toBe("Command");
  });
});

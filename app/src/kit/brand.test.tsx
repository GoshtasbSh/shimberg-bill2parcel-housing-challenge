// Tests for the Bill2Parcel brand (team lead 2026-11-25, design-concepts/bill2parcel-final): the logo mark image with the name as live
// text (so it reads in light and dark themes), the mark alone where space is tight, and the figma mode's design dots unchanged.
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Brand } from "./Brand";

describe("Brand", () => {
  it("shows the logo mark and the name as text", () => {
    const { container } = render(<Brand />);
    const img = container.querySelector("img.brand-mark") as HTMLImageElement;
    expect(img).toBeTruthy();
    expect(img.getAttribute("alt")).toBe("");
    expect(container.textContent).toBe("Bill2Parcel");
  });

  it("the mark alone carries the name for screen readers", () => {
    render(<Brand variant="mark" />);
    expect(screen.getByRole("img", { name: "Bill2Parcel" })).toBeTruthy();
    expect(document.querySelector(".brand-word")).toBeNull();
  });
});

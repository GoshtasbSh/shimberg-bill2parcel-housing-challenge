// Unit tests for the skip link (session V31-skip, WCAG 2.4.1): its text is the vocab term skip_to_main (generated into api/emptyValue.ts), and activating it moves focus
// to the h1 of the main landmark (or to main itself when main has no h1).
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { VOCAB } from "../api/vocab";
import { SkipLink } from "./SkipLink";
import { SKIP_TO_MAIN } from "../api/emptyValue";

describe("skip link", () => {
  it("its text is the vocab term skip_to_main", () => {
    expect(SKIP_TO_MAIN).toBe(VOCAB.terms.skip_to_main.label);
    render(<SkipLink />);
    expect(screen.getByRole("link", { name: SKIP_TO_MAIN })).toHaveClass("skip");
  });

  it("activating it focuses the main h1", () => {
    render(<><SkipLink /><nav><a href="/x">x</a></nav><main><h1 tabIndex={-1}>Title</h1></main></>);
    fireEvent.click(screen.getByRole("link", { name: SKIP_TO_MAIN }));
    expect(screen.getByRole("heading", { name: "Title" })).toHaveFocus();
  });

  it("with no h1 in main it focuses main, made focusable by script", () => {
    render(<><SkipLink /><main data-testid="m"><p>body</p></main></>);
    fireEvent.click(screen.getByRole("link", { name: SKIP_TO_MAIN }));
    expect(screen.getByTestId("m")).toHaveFocus();
    expect(screen.getByTestId("m")).toHaveAttribute("tabindex", "-1");
  });
});

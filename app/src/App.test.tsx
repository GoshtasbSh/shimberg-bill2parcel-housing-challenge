// Smoke test for the app shell: the page heading names the product.
// Session 00 made it; it holds no product logic.
import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import App from "./App";

describe("App", () => {
  it("renders the product name as the page heading", () => {
    render(<App />);
    expect(screen.getByRole("heading", { level: 1, name: "Bill2Parcel" })).toBeInTheDocument();
  });
});

// Tests for the routed app: the home route names the product and the gallery route renders the kit gallery.
// Session 09; a memory router stands in for the browser router.
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import App from "./App";

describe("App", () => {
  it("renders the product name as the page heading at the home route", () => {
    render(<MemoryRouter initialEntries={["/"]}><App /></MemoryRouter>);
    expect(screen.getByRole("heading", { level: 1, name: "Bill2Parcel" })).toBeInTheDocument();
  });

  // F1 WP2: /gallery is lazy-loaded (ARCH-18 first-route budget), so the heading arrives after the chunk resolves.
  it("renders the gallery at the gallery route", async () => {
    render(<MemoryRouter initialEntries={["/gallery"]}><App /></MemoryRouter>);
    expect(await screen.findByRole("heading", { level: 1, name: "Gallery" }, { timeout: 5000 })).toBeInTheDocument();
  });
});

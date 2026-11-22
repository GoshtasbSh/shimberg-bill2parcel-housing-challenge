// Tests for the routed app: the home route renders the D1 home page and the gallery route renders the kit gallery.
// Session F2 (WP1): "/" is the D1 page now (was the Session 09 placeholder), so the first test reads the D1 heading.
// Session 09; a memory router stands in for the browser router.
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import App from "./App";
import { HOME } from "./content/home";

describe("App", () => {
  it("renders the D1 heading at the home route, after the run's data loads", async () => {
    render(<MemoryRouter initialEntries={["/"]}><App /></MemoryRouter>);
    expect(await screen.findByRole("heading", { level: 1, name: HOME.title }, { timeout: 5000 })).toBeInTheDocument();
  });

  // F1 WP2: /gallery is lazy-loaded (ARCH-18 first-route budget), so the heading arrives after the chunk resolves.
  it("renders the gallery at the gallery route", async () => {
    render(<MemoryRouter initialEntries={["/gallery"]}><App /></MemoryRouter>);
    expect(await screen.findByRole("heading", { level: 1, name: "Gallery" }, { timeout: 5000 })).toBeInTheDocument();
  });
});

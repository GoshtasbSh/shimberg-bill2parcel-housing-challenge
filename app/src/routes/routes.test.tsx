// Tests for the route registries: public.tsx concatenates static, results and compare; workbench.tsx is its own list; App composes both.
// Session F1 made them (WP3), so F2 to F5 can add routes in separate files and / and /gallery keep working.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import App from "../App";
import { publicRoutes } from "./public";
import { compareRoutes } from "./public/compare";
import { resultsRoutes } from "./public/results";
import { staticRoutes } from "./public/static";
import { workbenchRoutes } from "./workbench";

describe("route registries", () => {
  it("public.tsx is static + results + compare, each empty at F1", () => {
    expect(publicRoutes).toEqual([...staticRoutes, ...resultsRoutes, ...compareRoutes]);
    expect([staticRoutes, resultsRoutes, compareRoutes, workbenchRoutes].map((r) => r.length)).toEqual([0, 0, 0, 0]);
  });
  it("App.tsx composes both registries", () => {
    const src = readFileSync(join(__dirname, "..", "App.tsx"), "utf8");
    expect(src).toMatch(/publicRoutes/);
    expect(src).toMatch(/workbenchRoutes/);
  });
  it("keeps / working", () => {
    render(<MemoryRouter initialEntries={["/"]}><App /></MemoryRouter>);
    expect(screen.getByRole("heading", { name: "Bill2Parcel" })).toBeInTheDocument();
  });
});

// The PageState refusal when the lazy RefusalPage chunk fails to load: the error boundary shows the minimal refusal (same h1 name,
// alert and main landmark, with the run_hash), never a blank page. Session F5r made it (lead gate BUG, 2026-11-09).
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { describe, expect, it, vi } from "vitest";
import { REFUSAL_TITLE } from "../gate/refusalTitle";
import { PageState } from "./PageState";

vi.mock("../gate/RefusalPage", () => {
  throw new Error("chunk load failed (planted)");
});

describe("PageState refusal when the RefusalPage chunk fails", () => {
  it("refused: the minimal refusal with the run_hash renders, not a blank page", async () => {
    const err = vi.spyOn(console, "error").mockImplementation(() => {});
    const run_hash = "b".repeat(64);
    const { container } = render(
      <MemoryRouter>
        <PageState result={{ status: "refused", refused: true, schema_version: "2.0.0", run_hash }}>{() => <h1>page</h1>}</PageState>
      </MemoryRouter>,
    );
    const h1 = await screen.findByRole("heading", { level: 1, name: REFUSAL_TITLE });
    expect(screen.getByRole("alert")).toContainElement(h1);
    expect(screen.getByRole("main", { name: REFUSAL_TITLE })).toBeInTheDocument();
    expect(screen.getByText(run_hash)).toBeInTheDocument();
    expect(container.querySelector("[data-page-state='refused-minimal']")).not.toBeNull();
    expect(screen.queryByText("page")).toBeNull();
    err.mockRestore();
  });
  it("error: the minimal refusal renders too", async () => {
    const err = vi.spyOn(console, "error").mockImplementation(() => {});
    render(
      <MemoryRouter>
        <PageState result={{ status: "error" }}>{() => <h1>page</h1>}</PageState>
      </MemoryRouter>,
    );
    expect(await screen.findByRole("heading", { level: 1, name: REFUSAL_TITLE })).toBeInTheDocument();
    expect(screen.getByText("unknown")).toBeInTheDocument();
    err.mockRestore();
  });
});

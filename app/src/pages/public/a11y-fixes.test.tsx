// Tests for two accessibility fixes the F2 WP3 checker confirmed: the D6 registry scroll box is a named, focusable region (2.1.1),
// and the pending and unknown-run page states sit in a main landmark (1.3.1, 2.4.1). Session F2 made it (lead fix after review).
import { render } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { describe, expect, it } from "vitest";
import { Card } from "../../kit/Card";
import { PageState, type PageResult } from "../../data/PageState";

describe("F2 a11y fixes", () => {
  it("Card passes the optional tabIndex, role and aria-label, and keeps its old output without them", () => {
    const { container } = render(<><Card as="section" className="x" tabIndex={0} role="region" ariaLabel="Methods registry">a</Card><Card>b</Card></>);
    const [one, two] = Array.from(container.children) as HTMLElement[];
    expect(one.getAttribute("tabindex")).toBe("0");
    expect(one.getAttribute("role")).toBe("region");
    expect(one.getAttribute("aria-label")).toBe("Methods registry");
    expect(two.outerHTML).toBe('<div class="card">b</div>');
  });
  it("pending and unknown-run states render inside one main landmark", () => {
    const states: PageResult<number>[] = [{ status: "pending" }, { status: "unknown_run", unknown_run: true, latest_run_of_bill: null }];
    for (const r of states) {
      const { container, unmount } = render(<MemoryRouter><PageState result={r}>{() => <p>x</p>}</PageState></MemoryRouter>);
      expect(container.querySelectorAll("main").length).toBe(1);
      unmount();
    }
  });
});

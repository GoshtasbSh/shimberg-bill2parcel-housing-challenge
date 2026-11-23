// Tests for the workbench login page (/workbench?login, a lazy view of the lazy /workbench entry so the first route gains no bytes; ARCH-24 (b) and TL12: password login against the API's own POST /api/login) and
// its return target: only a same-origin /workbench path is ever followed (no open redirect), the password lives in the input only and is
// cleared after each submit, a wrong login shows one generic message, a 429 shows the API's own reason, and nothing goes to web storage.
// Session V23 (deploy, lead GO on item 4) made them before the code; the credentials here are test strings only.
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import { afterEach, describe, expect, it } from "vitest";
import { ApiError, type Transport, type WbRequest } from "../api/workbench";
import { workbenchRoutes } from "../routes/workbench";
import { ApiProvider } from "./client";
import { LOGIN_COPY } from "./copy";
import { loginHref, safeReturn } from "./login";
import { ErrorBox } from "./states";

type Reply = { status: number; body: unknown };
function fake(replies: Record<string, Reply>): Transport & { calls: WbRequest[] } {
  const calls: WbRequest[] = [];
  return {
    calls,
    now: () => 0,
    timeZone: "UTC",
    async send(req) {
      calls.push(req);
      return replies[`${req.method} ${req.template}`] ?? { status: 404, body: { code: "not_found", reason: "There is nothing at this address.", items: [] } };
    },
  };
}

function Where(): React.JSX.Element {
  const l = useLocation();
  return <p data-testid="where">{l.pathname + l.search + l.hash}</p>;
}

/** The /workbench element on the login view; any other /workbench address shows where the router went (the dashboard is not under test). */
function LoginOr({ children }: { children: React.ReactNode }): React.JSX.Element {
  const l = useLocation();
  return new URLSearchParams(l.search).has("login") ? <>{children}</> : <Where />;
}

function page(t: Transport, at: string) {
  return render(
    <ApiProvider transport={t}>
      <MemoryRouter initialEntries={[at]}>
        <Routes>
          {workbenchRoutes.filter((r) => r.path === "/workbench").map((r) => <Route key={r.path} path={r.path} element={<LoginOr>{r.element}</LoginOr>} />)}
          <Route path="*" element={<Where />} />
        </Routes>
      </MemoryRouter>
    </ApiProvider>,
  );
}

async function submit(user: string, password: string): Promise<HTMLInputElement> {
  fireEvent.change(await screen.findByLabelText(LOGIN_COPY.user), { target: { value: user } });
  const pw = screen.getByLabelText(LOGIN_COPY.password) as HTMLInputElement;
  fireEvent.change(pw, { target: { value: password } });
  fireEvent.click(screen.getByRole("button", { name: LOGIN_COPY.submit }));
  return pw;
}

afterEach(() => {
  localStorage.clear();
  sessionStorage.clear();
});

describe("safeReturn: only a same-origin /workbench path (no open redirect)", () => {
  it("keeps a workbench path with its query and hash", () => {
    expect(safeReturn("/workbench")).toBe("/workbench");
    expect(safeReturn("/workbench/projects/p1/review?x=1#r2")).toBe("/workbench/projects/p1/review?x=1#r2");
  });
  it.each([
    null,
    undefined,
    "",
    "https://evil.example/workbench",
    "http:/workbench",
    "//evil.example/workbench",
    "///evil.example",
    "/\\evil.example",
    "\\\\evil.example\\workbench",
    "/workbench\\..\\evil",
    "javascript:alert(1)",
    "data:text/html,x",
    " /workbench",
    "/workbench\t/x",
    "/workbench//evil.example",
    "/workbench/../evil",
    "/workbench/%2e%2e/evil",
    "/workbenchx",
    "/workbench%2F%2Fevil.example",
    "/",
    "/fl/hb1/r1",
    "/workbench?login",
    "/workbench?x=1&login=1",
    "/workbench/projects/p1?login",
    `/workbench/${"a".repeat(3000)}`,
  ])("falls back to /workbench for %j", (raw) => {
    expect(safeReturn(raw)).toBe("/workbench");
  });
});

describe("login page (V23)", () => {
  it("adds no route to the first-route registry: it is the ?login view of /workbench", () => {
    expect(workbenchRoutes.some((r) => r.path.includes("login"))).toBe(false);
    expect(loginHref("/workbench/projects/p1")).toBe(`/workbench?login&next=${encodeURIComponent("/workbench/projects/p1")}`);
  });

  it("posts user and password to /api/login, clears the password and returns to the asked workbench page", async () => {
    const t = fake({ "POST /api/login": { status: 204, body: null } });
    page(t, `/workbench?login&next=${encodeURIComponent("/workbench/projects/p1?tab=2")}`);
    const pw = await submit("tester", "test-only-pass");
    await waitFor(() => expect(screen.getByTestId("where").textContent).toBe("/workbench/projects/p1?tab=2"));
    const posts = t.calls.filter((c) => c.method === "POST"); // V31-login: the page also probes GET /api/projects for the Log out card
    expect(posts).toHaveLength(1);
    expect(posts[0]).toMatchObject({ method: "POST", path: "/api/login", body: { user: "tester", password: "test-only-pass" } });
    expect(pw.value).toBe("");
    expect(JSON.stringify({ ...localStorage })).not.toContain("test-only-pass");
    expect(JSON.stringify({ ...sessionStorage })).not.toContain("test-only-pass");
  });

  it("never follows an outside return target", async () => {
    const t = fake({ "POST /api/login": { status: 204, body: null } });
    page(t, `/workbench?login&next=${encodeURIComponent("//evil.example/workbench")}`);
    await submit("tester", "test-only-pass");
    await waitFor(() => expect(screen.getByTestId("where").textContent).toBe("/workbench"));
  });

  it("a 401 shows one generic message, never the API's wording, and clears the password", async () => {
    const t = fake({ "POST /api/login": { status: 401, body: { code: "bad_login", reason: "no user named tester", items: [] } } });
    page(t, "/workbench?login");
    const pw = await submit("tester", "wrong");
    expect(await screen.findByRole("alert")).toHaveTextContent(LOGIN_COPY.wrong);
    expect(screen.queryByText(/no user named/)).toBeNull();
    expect(pw.value).toBe("");
    expect(screen.queryByTestId("where")).toBeNull();
  });

  it("a 429 shows the API's own rate-limit reason", async () => {
    const reason = "Too many requests; wait a minute and try again.";
    const t = fake({ "POST /api/login": { status: 429, body: { code: "rate_limited", reason, items: [] } } });
    page(t, "/workbench?login");
    await submit("tester", "x");
    expect(await screen.findByRole("alert")).toHaveTextContent(reason);
  });

  // V31-login: Log out shows only once a protected read (GET /api/projects) answers 200, so a signed-out visitor never sees it.
  it("log out: POST /api/logout; a server without login says so", async () => {
    const t = fake({ "GET /api/projects": { status: 200, body: [] }, "POST /api/logout": { status: 204, body: null } });
    page(t, "/workbench?login");
    fireEvent.click(await screen.findByRole("button", { name: LOGIN_COPY.logout }));
    expect(await screen.findByRole("status")).toHaveTextContent(LOGIN_COPY.loggedOut);
    expect(t.calls.map((c) => `${c.method} ${c.path}`)).toEqual(["GET /api/projects", "POST /api/logout"]);
    expect(screen.queryByRole("button", { name: LOGIN_COPY.logout })).toBeNull();

    const off = fake({ "GET /api/projects": { status: 200, body: [] } });
    page(off, "/workbench?login");
    fireEvent.click(await screen.findByRole("button", { name: LOGIN_COPY.logout }));
    expect((await screen.findAllByRole("status"))[1]).toHaveTextContent(LOGIN_COPY.loginOff);
  });

  it("signed out (a protected read answers 401 login_required): no Log out button", async () => {
    const t = fake({ "GET /api/projects": { status: 401, body: { code: "login_required", reason: "Log in to use this workbench.", items: [] } } });
    page(t, "/workbench?login");
    await screen.findByLabelText(LOGIN_COPY.user);
    await waitFor(() => expect(t.calls.map((c) => `${c.method} ${c.path}`)).toEqual(["GET /api/projects"]));
    expect(screen.queryByRole("button", { name: LOGIN_COPY.logout })).toBeNull();
    expect(screen.queryByText(LOGIN_COPY.logoutHead)).toBeNull();
  });

  it("a wrong login marks both fields aria-invalid, described by the alert; editing a field clears it", async () => {
    const t = fake({ "POST /api/login": { status: 401, body: { code: "bad_login", reason: "x", items: [] } } });
    page(t, "/workbench?login");
    const pw = await submit("tester", "wrong");
    const alert = await screen.findByRole("alert");
    const userField = screen.getByLabelText(LOGIN_COPY.user);
    for (const f of [userField, pw]) {
      expect(f).toHaveAttribute("aria-invalid", "true");
      expect(f.getAttribute("aria-describedby")).toBe(alert.id);
    }
    expect(alert.id).not.toBe("");
    fireEvent.change(pw, { target: { value: "a" } });
    for (const f of [userField, pw]) {
      expect(f).not.toHaveAttribute("aria-invalid");
      expect(f).not.toHaveAttribute("aria-describedby");
    }
  });
});

describe("a login_required refusal links to the login page (V23)", () => {
  it("links to /workbench?login with the current page as the return target", () => {
    render(
      <MemoryRouter initialEntries={["/workbench/projects/p1?x=1"]}>
        <ErrorBox error={new ApiError(401, { code: "login_required", reason: "Log in to use this workbench.", items: [] })} />
      </MemoryRouter>,
    );
    const a = screen.getByRole("link", { name: LOGIN_COPY.goLogin });
    expect(a.getAttribute("href")).toBe(`/workbench?login&next=${encodeURIComponent("/workbench/projects/p1?x=1")}`);
  });
  it("any other refusal shows no login link", () => {
    render(
      <MemoryRouter>
        <ErrorBox error={new ApiError(403, { code: "cross_site", reason: "x", items: [] })} />
      </MemoryRouter>,
    );
    expect(screen.queryByRole("link")).toBeNull();
  });
});

// The workbench states without a Figma frame (RUNBOOK-v3 section 5.0): pending (the W6-rerunning notice, aria-busy), error (the W2b
// error card; its text is the API's own reason and items, never invented) and empty (an F1 Card with a fixed string). Session F5 made it (WP1).
import { Link, useInRouterContext, useLocation } from "react-router";
import { ApiError } from "../api/workbench";
import { Card } from "../kit/Card";
import { LOGIN_COPY, NEW_COPY } from "./copy";
import { loginHref } from "./login";

export function Pending(): React.JSX.Element {
  return (
    <div className="wb-state" aria-busy="true">
      <span className="wb-pending" role="status">{NEW_COPY.pending}</span>
    </div>
  );
}

/** The API's reason and items exactly as sent; a non-API failure shows its own message (a network error, or a missing figma fixture). */
export function errorText(error: unknown): { reason: string; items: string[] } {
  if (error instanceof ApiError) return { reason: error.reason, items: error.items };
  return { reason: error instanceof Error ? error.message : String(error), items: [] };
}

export function ErrorBox({ error, id, compact = false, heading }: { error: unknown; id?: string; compact?: boolean; heading?: string }): React.JSX.Element {
  const { reason, items } = errorText(error);
  return (
    <div className="wb-err" role="alert" id={id} style={compact ? { marginTop: 0, padding: 12 } : undefined}>
      {heading ? <p className="wb-err-head">{heading}</p> : null}
      <p className={heading ? undefined : "wb-err-head"} style={heading ? undefined : { marginTop: 0 }}>{reason}</p>
      {items.length ? <ul>{items.map((i, n) => <li key={n}>{i}</li>)}</ul> : null}
      {error instanceof ApiError && error.code === "login_required" ? <LoginLink /> : null}
    </div>
  );
}

/** V23: a login_required refusal links to the login page, with this page as the return target (login.ts checks it on the way back). */
function LoginLink(): React.JSX.Element | null {
  return useInRouterContext() ? <LoginLinkIn /> : null;
}
function LoginLinkIn(): React.JSX.Element {
  const l = useLocation();
  return <p><Link to={loginHref(l.pathname + l.search + l.hash)}>{LOGIN_COPY.goLogin}</Link></p>;
}

/** L7 (WP2): "refused" only for a 4xx the API sent; a 5xx or a network failure gets a neutral heading. */
export function errorHeading(error: unknown): string {
  return error instanceof ApiError && error.status >= 400 && error.status < 500 ? NEW_COPY.errorTitle : NEW_COPY.errorTitleNoAnswer;
}

export function ErrorState({ error }: { error: unknown }): React.JSX.Element {
  return (
    <div className="wb-state">
      <h1 className="wb-h1">{errorHeading(error)}</h1>
      <ErrorBox error={error} />
    </div>
  );
}

export function Empty({ text, children }: { text: string; children?: React.ReactNode }): React.JSX.Element {
  return (
    <div className="wb-state wb-empty">
      <Card>
        <p>{text}</p>
        {children}
      </Card>
    </div>
  );
}

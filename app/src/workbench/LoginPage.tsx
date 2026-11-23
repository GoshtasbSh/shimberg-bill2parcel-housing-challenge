// /workbench?login: the password login in front of a hosted workbench (ARCH-24 (b), TL12 password login, D-4.12). It posts the user
// name and password to the API's own POST /api/login and, on success, returns to the ?next= workbench page (login.ts safeReturn, so
// never off the site). Session V23 (deploy, lead GO on item 4) made it; no Figma frame, built from F1 components and tokens.
import { useId, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router";
import { ApiError } from "../api/workbench";
import { Card } from "../kit/Card";
import { Button } from "../kit/Controls";
import { useApi } from "./client";
import { LOGIN_COPY } from "./copy";
import { safeReturn } from "./login";
import { ErrorBox } from "./states";
import "./workbench.css";

type Said = { kind: "wrong" } | { kind: "error"; error: unknown } | null;

export default function LoginPage(): React.JSX.Element {
  const api = useApi();
  const go = useNavigate();
  const [params] = useSearchParams();
  const id = useId();
  const [user, setUser] = useState("");
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState<Said>(null);
  const [out, setOut] = useState<string | null>(null);
  // The password stays in the input element only: read once at submit, cleared at once, never held in React state.
  const pw = useRef<HTMLInputElement>(null);

  const submit = async (e: React.FormEvent): Promise<void> => {
    e.preventDefault();
    const field = pw.current;
    if (!field || busy) return;
    const password = field.value;
    field.value = "";
    setBusy(true);
    setSaid(null);
    setOut(null);
    try {
      await api.login(user, password);
      go(safeReturn(params.get("next")), { replace: true });
    } catch (err) {
      // One message for every wrong login, whatever the API says, so the page never tells which part was wrong.
      setSaid(err instanceof ApiError && err.status === 401 ? { kind: "wrong" } : { kind: "error", error: err });
      setBusy(false);
      field.focus();
    }
  };

  const logout = async (): Promise<void> => {
    try {
      await api.logout();
      setOut(LOGIN_COPY.loggedOut);
    } catch (err) {
      setOut(err instanceof ApiError && err.status === 404 ? LOGIN_COPY.loginOff : (err instanceof Error ? err.message : String(err)));
    }
  };

  const errId = `${id}-err`;
  return (
    <main className="wb-solo wb-login">
      <h1 className="wb-h1">{LOGIN_COPY.title}</h1>
      <Card>
        <p>{LOGIN_COPY.intro}</p>
        <form className="wb-form" onSubmit={(e) => void submit(e)} aria-describedby={said ? errId : undefined}>
          <label htmlFor={`${id}-user`}>{LOGIN_COPY.user}</label>
          <input id={`${id}-user`} name="username" type="text" autoComplete="username" autoCapitalize="none" spellCheck={false} required maxLength={128} value={user} onChange={(e) => setUser(e.target.value)} autoFocus />
          <label htmlFor={`${id}-pw`}>{LOGIN_COPY.password}</label>
          <input id={`${id}-pw`} ref={pw} name="password" type="password" autoComplete="current-password" required maxLength={1024} />
          {said?.kind === "wrong" ? (
            <div className="wb-err" role="alert" id={errId} style={{ marginTop: 0, padding: 12 }}>
              <p className="wb-err-head" style={{ marginTop: 0 }}>{LOGIN_COPY.wrong}</p>
            </div>
          ) : said ? (
            <ErrorBox error={said.error} id={errId} compact />
          ) : null}
          <Button kind="primary" size="m" type="submit" disabled={busy}>{busy ? LOGIN_COPY.busy : LOGIN_COPY.submit}</Button>
        </form>
      </Card>
      <Card>
        <p className="wb-err-head" style={{ marginTop: 0 }}>{LOGIN_COPY.logoutHead}</p>
        <Button kind="secondary" size="m" onClick={() => void logout()}>{LOGIN_COPY.logout}</Button>
        <p role="status" aria-live="polite">{out ?? ""}</p>
      </Card>
    </main>
  );
}

// Desktop layout with top bar, a fixed rail and the main column, plus AppShell that picks desktop or phone.
// Session 09; the choice follows matchMedia at 480 px and updates live when the window changes.
import { useEffect, useState } from "react";
import { PhoneShell } from "./PhoneShell";

type DesktopShellProps = { top: React.ReactNode; rail: React.ReactNode; children: React.ReactNode };

export function DesktopShell({ top, rail, children }: DesktopShellProps): React.JSX.Element {
  return (
    <div style={{ minHeight: "100vh", background: "var(--bg)" }}>
      {top}
      <div style={{ display: "flex", alignItems: "flex-start" }}>
        {rail}
        <main style={{ flex: 1, minWidth: 0, padding: 24 }}>{children}</main>
      </div>
    </div>
  );
}

const PHONE_QUERY = "(max-width: 480px)";

function usePhone(): boolean {
  const [phone, setPhone] = useState(() => typeof window.matchMedia === "function" && window.matchMedia(PHONE_QUERY).matches);
  useEffect(() => {
    if (typeof window.matchMedia !== "function") return;
    const mq = window.matchMedia(PHONE_QUERY);
    const on = (): void => setPhone(mq.matches);
    on();
    mq.addEventListener("change", on);
    return () => mq.removeEventListener("change", on);
  }, []);
  return phone;
}

type AppShellProps = { top: React.ReactNode; rail: React.ReactNode; map: React.ReactNode; sheet: React.ReactNode; nav: React.ReactNode; children: React.ReactNode };

export function AppShell({ top, rail, map, sheet, nav, children }: AppShellProps): React.JSX.Element {
  return usePhone() ? <PhoneShell top={top} map={map} sheet={sheet} nav={nav} /> : <DesktopShell top={top} rail={rail}>{children}</DesktopShell>;
}

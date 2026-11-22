// Desktop layout with top bar, a fixed rail and the main column, plus AppShell that picks desktop or phone.
// Session 09; the choice follows matchMedia at 480 px and updates live when the window changes. Session F2 (WP1) added the public
// desktop shell (PublicDesktopShell: the D1 top bar over the page, optional breadcrumb and footer) and PublicShell, which picks the
// desktop or phone render of a public page at the same 480 px; the existing exports keep their props.
import { useEffect, useState } from "react";
import { fk, type FigmaKeyed } from "../kit/figmaKey";
import { PhoneShell } from "./PhoneShell";
import "./public-shell.css";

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

/** True at 480 px or less (the phone frames); live on resize. Exported for the public pages (F2). */
export function usePhone(): boolean {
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

type PublicDesktopShellProps = FigmaKeyed & { top: React.ReactNode; breadcrumb?: React.ReactNode; footer?: React.ReactNode; children: React.ReactNode };

/** A public desktop page: the top bar, an optional breadcrumb row, the page (which brings its own main landmark, so the refusal page,
 *  which renders its own main, never nests one) and an optional provenance footer. */
export function PublicDesktopShell({ top, breadcrumb, footer, children, figmaKey }: PublicDesktopShellProps): React.JSX.Element {
  return (
    <div className="ps-desk" {...fk(figmaKey)}>
      {top}
      {breadcrumb}
      {children}
      {footer}
    </div>
  );
}

/** Renders the phone page at 480 px or less and the desktop page above it (AppShell's rule), for public routes. */
export function PublicShell({ desktop, phone }: { desktop: () => React.ReactNode; phone: () => React.ReactNode }): React.JSX.Element {
  return <>{usePhone() ? phone() : desktop()}</>;
}

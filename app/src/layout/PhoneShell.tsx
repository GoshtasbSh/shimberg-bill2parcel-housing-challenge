// Phone layout: collapsed top bar, a map filling 46 percent of the viewport height, then the sheet and bottom nav.
// Session 09; the sheet and nav are fixed, so the page reserves space beneath the map.
type PhoneShellProps = { top: React.ReactNode; map: React.ReactNode; sheet: React.ReactNode; nav: React.ReactNode };

export function PhoneShell({ top, map, sheet, nav }: PhoneShellProps): React.JSX.Element {
  return (
    <div style={{ minHeight: "100vh", background: "var(--bg)", paddingBottom: "calc(96px + env(safe-area-inset-bottom))" }}>
      {top}
      <main>
        <div data-testid="phone-map" style={{ height: "46vh", background: "var(--water)", overflow: "hidden", position: "relative" }}>
          {map}
        </div>
      </main>
      {sheet}
      {nav}
    </div>
  );
}

// The top bar (64 px desktop, 60 px phone) with the brand, the optional demo pill, selectors and theme toggle, plus the breadcrumb.
// Session 09; layout sizes sit in inline styles so the chrome needs no extra stylesheet. Session F1 (WP2) let the phone selector
// pills share the row and wrap their text (.tb-phone-sel in components.css), so 320 px has no page-level horizontal scroll (1.4.10), and shows the
// breadcrumb on phones too, wrapped under the selectors, so its links stay reachable at 320 px (1.4.10 loss of function).
import { Icon } from "./Icons";
import { ThemeToggle } from "./Controls";
import { Chip } from "./Pills";

type TopBarProps = {
  fixture: boolean;
  selectors: React.ReactNode;
  /** Breadcrumb or other context shown after the demo pill on desktop. */
  crumbs?: React.ReactNode;
  /** When set, the bar collapses to brand and a menu button (phone). */
  onMenu?: () => void;
};

const DOT_COLORS = ["var(--coral)", "var(--amber)", "var(--accent)"];

export function TopBar({ fixture, selectors, crumbs, onMenu }: TopBarProps): React.JSX.Element {
  const compact = onMenu !== undefined;
  return (
    <header style={{ position: "sticky", top: 0, zIndex: 30, background: "var(--surface)", borderBottom: "1px solid var(--line)", minHeight: compact ? 60 : 64 }}>
      <div style={{ minHeight: compact ? 60 : 64, display: "flex", alignItems: "center", gap: compact ? 10 : 16, padding: compact ? "0 16px" : "0 24px", flexWrap: "wrap" }}>
        <span style={{ display: "flex", alignItems: "center", gap: 10, fontWeight: 600, fontSize: 18, minHeight: 44, color: "var(--text)" }}>
          <span data-testid="brand-dots" style={{ display: "inline-flex", gap: 4 }}>
            {DOT_COLORS.map((c) => (
              <i key={c} style={{ width: 8, height: 8, borderRadius: "50%", display: "block", background: c }} />
            ))}
          </span>
          Bill2Parcel
        </span>
        {fixture ? (
          <span style={{ background: "var(--accent-soft)", color: "var(--accent-dark)", fontSize: 12, fontWeight: 500, display: "inline-flex", alignItems: "center", height: 24, padding: "0 10px", borderRadius: 12, whiteSpace: "nowrap" }}>Illustrative demo</span>
        ) : null}
        {compact ? null : crumbs}
        <span style={{ flex: 1 }} />
        {compact ? null : <div style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center" }}>{selectors}</div>}
        {compact ? (
          <button type="button" className="iconbtn" aria-label="Open menu" onClick={onMenu}>
            <Icon name="menu" />
          </button>
        ) : (
          <ThemeToggle />
        )}
        {compact && crumbs ? <div className="tb-phone-crumbs" style={{ order: 6, width: "100%", paddingBottom: 8 }}>{crumbs}</div> : null}
        {compact && selectors ? <div data-testid="phone-selectors" className="tb-phone-sel" style={{ order: 5, width: "100%", display: "grid", gridTemplateColumns: "repeat(2, minmax(0, 1fr))", gap: 8, padding: "0 0 12px" }}>{selectors}</div> : null}
      </div>
      {fixture ? (
        <div style={{ display: "flex", alignItems: "center", gap: 8, height: 28, padding: compact ? "0 16px" : "0 24px", background: "var(--surface-2)", color: "var(--text-2)", fontSize: 12, borderTop: "1px solid var(--line)", overflow: "hidden" }}>
          <b style={{ fontWeight: 600, color: "var(--text)" }}>Illustrative numbers for design review</b>
          <span>All values on this page are fixtures, not model output.</span>
        </div>
      ) : null}
    </header>
  );
}

export type Crumb = { label: string; mono?: boolean; href?: string };

/** Path to the current page; mono items render as chips, the last plain item is bold. */
export function Breadcrumb({ items }: { items: Crumb[] }): React.JSX.Element {
  const lastPlain = items.reduce((acc, c, i) => (c.mono ? acc : i), -1);
  return (
    <nav aria-label="Breadcrumb" style={{ display: "flex", alignItems: "center", gap: 8, color: "var(--text-2)", minWidth: 0 }}>
      {items.map((c, i) => (
        <span key={`${c.label}-${i}`} style={{ display: "inline-flex", alignItems: "center", gap: 8, minWidth: 0 }}>
          {i > 0 && !c.mono ? <Icon name="right" size={16} /> : null}
          {c.mono ? (
            <Chip mono>{c.label}</Chip>
          ) : i === lastPlain ? (
            <strong style={{ color: "var(--text)", fontWeight: 600, whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis" }}>{c.label}</strong>
          ) : (
            <a href={c.href ?? "#"} style={{ color: "var(--text-2)", textDecoration: "none", minHeight: 44, display: "inline-flex", alignItems: "center", whiteSpace: "nowrap" }}>{c.label}</a>
          )}
        </span>
      ))}
    </nav>
  );
}

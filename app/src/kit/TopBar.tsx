// The 64 px top bar with the brand, the optional demo pill, selectors and theme toggle, plus the breadcrumb.
// Session 09; layout sizes sit in inline styles so the chrome needs no extra stylesheet.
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
    <header style={{ position: "sticky", top: 0, zIndex: 30, background: "var(--surface)", borderBottom: "1px solid var(--line)", minHeight: 64 }}>
      <div style={{ minHeight: 64, display: "flex", alignItems: "center", gap: compact ? 10 : 16, padding: compact ? "0 16px" : "0 24px", flexWrap: compact ? "nowrap" : "wrap" }}>
        <span style={{ display: "flex", alignItems: "center", gap: 10, fontWeight: 600, fontSize: 18, minHeight: 44, color: "var(--text)" }}>
          <span data-testid="brand-dots" style={{ display: "inline-flex", gap: 4 }}>
            {DOT_COLORS.map((c) => (
              <i key={c} style={{ width: 8, height: 8, borderRadius: "50%", display: "block", background: c }} />
            ))}
          </span>
          Bill2Parcel
        </span>
        {fixture ? (
          <span style={{ background: "var(--accent-soft)", color: "var(--accent-dark)", fontSize: 12, fontWeight: 500, padding: "4px 10px", borderRadius: 14, whiteSpace: "nowrap" }}>Illustrative demo</span>
        ) : null}
        {compact ? null : crumbs}
        <span style={{ flex: 1 }} />
        {compact ? null : <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>{selectors}</div>}
        {compact ? (
          <button type="button" className="iconbtn" aria-label="Open menu" onClick={onMenu}>
            <Icon name="menu" />
          </button>
        ) : (
          <ThemeToggle />
        )}
      </div>
      {fixture ? (
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap", padding: compact ? "8px 16px" : "8px 24px", background: "var(--warn-soft)", color: "var(--warn)", fontSize: 13, borderTop: "1px solid var(--line)" }}>
          <b>Illustrative numbers for design review</b>
          <span>All values on this page are fixtures, not model output.</span>
        </div>
      ) : null}
    </header>
  );
}

export type Crumb = { label: string; mono?: boolean };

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
            <span style={{ whiteSpace: "nowrap" }}>{c.label}</span>
          )}
        </span>
      ))}
    </nav>
  );
}

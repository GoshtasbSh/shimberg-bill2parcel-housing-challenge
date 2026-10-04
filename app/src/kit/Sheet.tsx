// The phone bottom sheet with a keyboard-operable handle that cycles three snaps, and the bottom nav of 64 px plus the safe area.
// Session 09; the snap height transition is removed when the user prefers reduced motion.
import { useRef } from "react";
import { Icon, type IconName } from "./Icons";

export type Snap = "collapsed" | "half" | "full";
const NEXT: Record<Snap, Snap> = { collapsed: "half", half: "full", full: "collapsed" };
const HEIGHT: Record<Snap, string> = { collapsed: "72px", half: "50vh", full: "88vh" };

function reducedMotion(): boolean {
  return typeof window !== "undefined" && typeof window.matchMedia === "function" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

type SheetProps = { snap: Snap; onSnap: (s: Snap) => void; children: React.ReactNode };

/** Enter or Space on the handle moves to the next snap; Escape anywhere inside collapses it. */
export function Sheet({ snap, onSnap, children }: SheetProps): React.JSX.Element {
  const handle = useRef<HTMLButtonElement>(null);
  return (
    <section
      data-testid="sheet"
      data-snap={snap}
      aria-label="Details sheet"
      onKeyDown={(e) => {
        if (e.key === "Escape" && snap !== "collapsed") {
          onSnap("collapsed");
          handle.current?.focus();
        }
      }}
      style={{ position: "fixed", left: 0, right: 0, bottom: "calc(64px + env(safe-area-inset-bottom))", zIndex: 20, height: HEIGHT[snap], background: "var(--surface)", borderRadius: "20px 20px 0 0", boxShadow: "var(--shadow)", display: "flex", flexDirection: "column", transition: reducedMotion() ? "none" : "height .25s ease" }}
    >
      <button
        ref={handle}
        type="button"
        aria-label={`Resize sheet, now ${snap}`}
        aria-expanded={snap !== "collapsed"}
        onClick={() => onSnap(NEXT[snap])}
        style={{ flex: "none", minHeight: 44, border: 0, background: "none", display: "flex", alignItems: "center", justifyContent: "center", color: "var(--text)" }}
      >
        <span aria-hidden="true" style={{ width: 40, height: 4, borderRadius: 2, background: "var(--line-2)" }} />
      </button>
      <div style={{ flex: 1, overflow: "auto", padding: "8px 16px 16px", fontSize: 16 }}>{children}</div>
    </section>
  );
}

export type NavItem = { id: string; label: string; icon: IconName; href?: string };

export function BottomNav({ items, active }: { items: NavItem[]; active: string }): React.JSX.Element {
  return (
    <nav aria-label="Primary" className="bottom-nav" style={{ position: "fixed", left: 0, right: 0, bottom: 0, height: "calc(64px + env(safe-area-inset-bottom))", boxSizing: "border-box", display: "flex", background: "var(--surface)", borderTop: "1px solid var(--line)", zIndex: 40 }}>
      <style>{".bottom-nav{padding-bottom:env(safe-area-inset-bottom)}"}</style>
      {items.map((it) => {
        const on = it.id === active;
        return (
          <a
            key={it.id}
            href={it.href ?? `#${it.id}`}
            aria-current={on ? "page" : undefined}
            style={{ flex: 1, minHeight: 44, display: "flex", flexDirection: "column", alignItems: "center", justifyContent: "center", gap: 4, color: on ? "var(--accent-dark)" : "var(--text-2)", textDecoration: "none", fontWeight: 500 }}
          >
            <Icon name={it.icon} />
            <span style={{ fontSize: 12 }}>{it.label}</span>
          </a>
        );
      })}
    </nav>
  );
}

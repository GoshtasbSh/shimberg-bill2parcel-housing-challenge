// The phone bottom sheet with a keyboard-operable handle that cycles three snaps, and the bottom nav of 64 px plus the safe area.
// Session 09; Session F1 gave the sheet the Figma Elevation/3 sheet shadow. The snap height transition is removed when the user prefers reduced motion.
import { useEffect, useRef, useState } from "react";
import { Icon, type IconName } from "./Icons";

export type Snap = "collapsed" | "half" | "full";
const NEXT: Record<Snap, Snap> = { collapsed: "half", half: "full", full: "collapsed" };
const HEIGHT: Record<Snap, string> = { collapsed: "72px", half: "50vh", full: "80vh" };

const QUERY = "(prefers-reduced-motion: reduce)";

function reducedNow(): boolean {
  return typeof window !== "undefined" && typeof window.matchMedia === "function" && window.matchMedia(QUERY).matches;
}

/** Follows the live reduced motion preference, not just its value at first render. */
function useReducedMotion(): boolean {
  const [reduce, setReduce] = useState(reducedNow);
  useEffect(() => {
    if (typeof window === "undefined" || typeof window.matchMedia !== "function") return;
    const mq = window.matchMedia(QUERY);
    const update = (): void => setReduce(window.matchMedia(QUERY).matches);
    mq.addEventListener?.("change", update);
    return () => mq.removeEventListener?.("change", update);
  }, []);
  return reduce;
}

type SheetProps = { snap: Snap; onSnap: (s: Snap) => void; children: React.ReactNode };

/** Enter or Space on the handle moves to the next snap; Escape anywhere inside collapses it. */
export function Sheet({ snap, onSnap, children }: SheetProps): React.JSX.Element {
  const handle = useRef<HTMLButtonElement>(null);
  const reduce = useReducedMotion();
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
      style={{ position: "fixed", left: 0, right: 0, bottom: "calc(64px + env(safe-area-inset-bottom))", zIndex: 35, height: HEIGHT[snap], maxHeight: "80vh", background: "var(--surface)", borderRadius: "20px 20px 0 0", boxShadow: "var(--elevation-3-sheet)", display: "flex", flexDirection: "column", transition: reduce ? "none" : "height .25s ease" }}
    >
      <button
        ref={handle}
        type="button"
        aria-label={`Resize sheet, now ${snap}`}
        aria-expanded={snap !== "collapsed"}
        onClick={() => onSnap(NEXT[snap])}
        style={{ flex: "none", display: "flex", alignItems: "center", justifyContent: "center", width: "100%", minHeight: 44, padding: 0, border: 0, background: "none", cursor: "pointer" }}
      >
        <span aria-hidden="true" style={{ display: "block", width: 40, height: 4, borderRadius: 2, background: "var(--line-2)" }} />
      </button>
      <div inert={snap === "collapsed"} style={{ flex: 1, overflow: "auto", padding: "0 16px calc(16px + env(safe-area-inset-bottom))", fontSize: 16 }}>{children}</div>
    </section>
  );
}

export type NavItem = { id: string; label: string; icon: IconName; href?: string; onClick?: () => void };

export function BottomNav({ items, active }: { items: NavItem[]; active: string }): React.JSX.Element {
  return (
    <nav aria-label="Primary" className="bottom-nav" style={{ position: "fixed", left: 0, right: 0, bottom: 0, height: "calc(64px + env(safe-area-inset-bottom))", boxSizing: "border-box", display: "flex", background: "var(--surface)", borderTop: "1px solid var(--line)", zIndex: 40 }}>
      <style>{".bottom-nav{padding-bottom:env(safe-area-inset-bottom)}"}</style>
      {items.map((it) => {
        const on = it.id === active;
        const style = { flex: 1, minHeight: 44, display: "flex", flexDirection: "column" as const, alignItems: "center", justifyContent: "center", gap: 4, color: on ? "var(--accent-dark)" : "var(--text-2)", textDecoration: "none", fontWeight: 500 };
        const inner = (
          <>
            <Icon name={it.icon} />
            <span style={{ fontSize: 12 }}>{it.label}</span>
          </>
        );
        // An item with an action and no address is a button (the prototype's More), the rest are links.
        if (it.onClick && !it.href) {
          return (
            <button key={it.id} type="button" onClick={it.onClick} aria-current={on ? "page" : undefined} style={{ ...style, border: 0, background: "none", font: "inherit", fontWeight: 500 }}>
              {inner}
            </button>
          );
        }
        return (
          <a key={it.id} href={it.href ?? `#${it.id}`} aria-current={on ? "page" : undefined} style={style}>
            {inner}
          </a>
        );
      })}
    </nav>
  );
}

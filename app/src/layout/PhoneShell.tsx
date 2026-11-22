// Phone layout: collapsed top bar, a map filling 46 percent of the viewport height, then the sheet and bottom nav.
// Session 09; the sheet and nav are fixed, so the page reserves space beneath the map. Session F2 (WP1) added the public phone shell
// (PublicPhoneShell, BottomNav) below; the exports above keep their props.
import { fk, type FigmaKeyed } from "../kit/figmaKey";
import { IconFileText } from "../kit/figma-icons/file-text";
import { IconGrid } from "../kit/figma-icons/grid";
import { IconMap } from "../kit/figma-icons/map";
import { IconMenu } from "../kit/figma-icons/menu";
import { withBase } from "../routes/basename";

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

// ---------------------------------------------------------------------------------------------------------------------------------
// Session F2 (WP1): the public phone shell as M1 draws it, a 56 px top bar, one scroll region and the 72 px bottom nav, which pages
// (M1, and M12/M15 in WP2) wrap their content with. PhoneShell above stays as it was for the workbench and the gallery.

export type BottomNavItem = { id: "questions" | "results" | "rules" | "more"; label: string; href: string; current?: boolean } | null;
const NAV_ICON = { questions: IconGrid, results: IconMap, rules: IconFileText, more: IconMenu } as const;
const NAV_ICON_NAME = { questions: "grid", results: "map", rules: "file-text", more: "menu" } as const;

/** The drawn bottom nav: four sections in frame order (layer Frame[i]); an item renders only when the page passes it. */
export function BottomNav({ items, label, figmaKey, even }: FigmaKeyed & { items: BottomNavItem[]; label: string; even?: boolean }): React.JSX.Element {
  // even (Session F2 WP2): the M12 and M15 frames share the bar width out evenly (four 93.5 px items) instead of M1's 88 px items.
  return (
    <nav className={even ? "ps-bnav even" : "ps-bnav"} aria-label={label} {...fk(figmaKey)}>
      {items.map((it, i) => {
        // An absent item renders nothing (no empty placeholder for assistive technology); Session F2 (WP2).
        if (!it) return null;
        const Glyph = NAV_ICON[it.id];
        return (
          <a key={it.id} href={withBase(it.href)} className="ps-bnav-item" aria-current={it.current ? "page" : undefined} {...fk(figmaKey, `Frame[${i}]`)}>
            <span className="ps-bnav-pill" {...fk(figmaKey, `Frame[${i}]/Frame[0]`)}>
              <Glyph size={20} {...fk(figmaKey, `Frame[${i}]/Frame[0]/Icon/${NAV_ICON_NAME[it.id]}[0]`)} />
            </span>
            <span className="ps-bnav-label" {...fk(figmaKey, `Frame[${i}]/${it.label}[0]`)}>{it.label}</span>
          </a>
        );
      })}
    </nav>
  );
}

type PublicPhoneShellProps = FigmaKeyed & { top: React.ReactNode; nav: React.ReactNode; children: React.ReactNode; scrollKey?: string; flow?: boolean };

/** M1 layout: the top bar, then one keyboard-reachable scroll region between the bars, then the fixed bottom nav. With flow (Session F2
 *  WP2, the M12 and M15 full-page frames) the page itself scrolls and the bottom nav follows the content, as those frames draw it. */
export function PublicPhoneShell({ top, nav, children, figmaKey, scrollKey, flow }: PublicPhoneShellProps): React.JSX.Element {
  return (
    <div className={flow ? "ps-phone flow" : "ps-phone"} {...fk(figmaKey)}>
      {top}
      <div className="ps-pscroll" {...(scrollKey ? { "data-figma-key": scrollKey } : {})}>
        {children}
      </div>
      {nav}
    </div>
  );
}

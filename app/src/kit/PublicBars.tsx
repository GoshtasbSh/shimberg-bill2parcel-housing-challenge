// The public site bars as the frames draw them: the D1 desktop top bar (64 px) and the M1 phone top bar (56 px), plus the theme flip.
// Session F2 made it (WP1) as a new kit component beside TopBar.tsx (F1 carryover, add-only: TopBar keeps its props and pixels). It is its
// own module and imports each icon file directly, so the first route ("/") does not pull the gallery's kit modules into its chunk.
// Every part is optional: an item renders only when the page passes it, so outside the Vite mode figma a control with no built feature
// behind it is simply absent (RUNBOOK-v3 section 5.0 Actions). figmaKey is the bar's frame key ("d1/Top bar[0]").
import { useId, useRef, useState } from "react";
import { fk, type FigmaKeyed } from "./figmaKey";
import { Brand } from "./Brand";
import { IconChevronDown } from "./figma-icons/chevron-down";
import { IconCommand } from "./figma-icons/command";
import { IconFileText } from "./figma-icons/file-text";
import { IconMoon } from "./figma-icons/moon";
import { IconSearch } from "./figma-icons/search";
import { withBase } from "../routes/basename";
import { setThemeChoice } from "./theme";

/** True when the page shows the dark theme (data-theme, else the system preference). */
export function isDarkTheme(): boolean {
  if (typeof document === "undefined") return false;
  const set = document.documentElement.getAttribute("data-theme");
  return set ? set === "dark" : typeof matchMedia === "function" && matchMedia("(prefers-color-scheme: dark)").matches;
}

/** Flips data-theme on the root element between light and dark (the same rule as ThemeToggle in Controls.tsx). */
export function toggleTheme(): void {
  setThemeChoice(isDarkTheme() ? "light" : "dark"); // remembered in this browser (team lead 2026-11-25)
}

/** The theme button's pressed state (dark shown), kept in step with each toggle; Session F2 (WP2) added it for WCAG 4.1.2. */
function useDarkPressed(onToggle: () => void): [boolean, () => void] {
  const [dark, setDark] = useState(isDarkTheme);
  return [dark, () => {
    onToggle();
    setDark(isDarkTheme());
  }];
}

export type PublicNavItem = { id: string; label: string; href: string; current?: boolean };
/** A text placed by its own Figma key (later fields carry their node key; copy uses the layer path). */
export type KeyedText = { text: string; key?: string };

type SearchProps = { label: string; onOpen?: () => void; expanded?: boolean; controls?: string };

type PublicTopBarProps = FigmaKeyed & {
  /** The five drawn sections in frame order; the frame index of each item is its position in the full list (layer Frame[i]). */
  nav: Array<PublicNavItem | null>;
  navLabel: string;
  /** Place search (figma mode as drawn; hidden elsewhere until V28 wires it). */
  search?: (SearchProps & { placeholder: string; shortcut: string }) | null;
  /** The bill and run of the page, shown as the drawn picker; absent when either value is unknown. */
  picker?: { label: string; bill: KeyedText; run: KeyedText } | null;
  theme: { label: string; onToggle: () => void };
};

/** U+2318 (the Mac command key) is in no shipped font: draw it with the generated command icon (decision D5, like GlyphText). */
function shortcutText(s: string): React.ReactNode {
  if (!s.startsWith("\u2318")) return s;
  return (
    <>
      <IconCommand data-glyph="2318" />
      {s.slice(1)}
    </>
  );
}

const keyOf = (t: KeyedText) => (t.key ? { "data-figma-key": t.key } : {});

export function PublicTopBar({ figmaKey, nav, navLabel, search, picker, theme }: PublicTopBarProps): React.JSX.Element {
  const k = (layer: string) => fk(figmaKey, layer);
  const [dark, toggle] = useDarkPressed(theme.onToggle);
  return (
    <header className="ps-top" {...fk(figmaKey)}>
      <a className="ps-brand-link" href={withBase("/")}><Brand figmaKey={figmaKey ? `${figmaKey}/Brand[0]` : undefined} /></a>
      <nav aria-label={navLabel} className="ps-nav" {...k("Frame[0]")}>
        {nav.map((item, i) =>
          item ? (
            <a key={item.id} href={withBase(item.href)} className="ps-nav-item" aria-current={item.current ? "page" : undefined} {...k(`Frame[0]/Frame[${i}]`)}>
              <span {...k(`Frame[0]/Frame[${i}]/${item.label}[0]`)}>{item.label}</span>
            </a>
          ) : null,
        )}
      </nav>
      <span className="ps-spacer" aria-hidden="true" />
      {search ? (
        <button type="button" className="ps-search" aria-expanded={search.expanded} aria-controls={search.controls} onClick={search.onOpen} {...k("Frame[2]")}>
          <IconSearch size={16} {...k("Frame[2]/Icon/search[0]")} />
          <span className="ps-search-text" {...k(`Frame[2]/${search.placeholder}[0]`)}>{search.placeholder}</span>
          <span className="ps-kbd" aria-hidden="true" {...k("Frame[2]/Frame[0]")}>
            <span {...k(`Frame[2]/Frame[0]/${search.shortcut}[0]`)}>{shortcutText(search.shortcut)}</span>
          </span>
        </button>
      ) : null}
      {picker ? (
        <div className="ps-picker" role="group" aria-label={picker.label} {...k("Frame[3]")}>
          <IconFileText size={16} {...k("Frame[3]/Icon/file-text[0]")} />
          <span className="ps-picker-bill" {...keyOf(picker.bill)}>{picker.bill.text}</span>
          <span className="ps-picker-run" {...keyOf(picker.run)}>{picker.run.text}</span>
          <IconChevronDown size={14} {...k("Frame[3]/Icon/chevron-down[0]")} />
        </div>
      ) : null}
      <button type="button" className="ps-theme" aria-label={theme.label} aria-pressed={dark} onClick={toggle} {...k("Frame[4]")}>
        <IconMoon size={18} {...k("Frame[4]/Icon/moon[0]")} />
      </button>
    </header>
  );
}

/** The phone section menu (Session F2r WP-B): the D1 top bar's sections and theme button, under the same roles and names. */
export type PhoneMenuProps = { label: string; navLabel: string; nav: Array<PublicNavItem | null>; theme: { label: string; onToggle: () => void } };

/** A disclosure button hidden until keyboard focus (the phone frames draw no menu control, so no frame gains a pixel while it is
 *  closed and unfocused), with its panel right after it in Tab order. Escape closes it and returns focus to the button (WCAG 1.4.10
 *  at 320 px, 2.1.1, 4.1.2). A disclosure, not role="menu", so the items keep their link and button roles. */
function PhoneMenu({ label, navLabel, nav, theme }: PhoneMenuProps): React.JSX.Element {
  const [open, setOpen] = useState(false);
  const [dark, toggle] = useDarkPressed(theme.onToggle);
  const btn = useRef<HTMLButtonElement>(null);
  const id = useId();
  const onKeyDown = (e: React.KeyboardEvent) => {
    if (e.key !== "Escape" || !open) return;
    e.stopPropagation();
    setOpen(false);
    btn.current?.focus();
  };
  return (
    <div className="ps-pmenu-wrap" onKeyDown={onKeyDown}>
      <button ref={btn} type="button" className="ps-pmenu" aria-expanded={open} aria-controls={id} onClick={() => setOpen((o) => !o)}>
        {label}
      </button>
      {open ? (
        <nav id={id} className="ps-pmenu-panel" aria-label={navLabel}>
          {nav.map((item) =>
            item ? (
              <a key={item.id} href={withBase(item.href)} className="ps-nav-item" aria-current={item.current ? "page" : undefined}>{item.label}</a>
            ) : null,
          )}
          <button type="button" className="ps-theme" aria-label={theme.label} aria-pressed={dark} onClick={toggle}>
            <IconMoon size={18} />
          </button>
        </nav>
      ) : null}
    </div>
  );
}

type PhoneTopBarProps = FigmaKeyed & { picker?: { label: string; bill: KeyedText } | null; search?: SearchProps | null; menu?: PhoneMenuProps | null };

/** The M1 phone top bar (56 px): brand, the bill pill and the search button; with menu (Session F2r) also the hidden section menu. */
export function PhoneTopBar({ figmaKey, picker, search, menu }: PhoneTopBarProps): React.JSX.Element {
  const k = (layer: string) => fk(figmaKey, layer);
  return (
    <header className="ps-ptop" {...fk(figmaKey)}>
      <a className="ps-brand-link" href={withBase("/")}><Brand figmaKey={figmaKey ? `${figmaKey}/Brand[0]` : undefined} /></a>
      {menu ? <PhoneMenu {...menu} /> : null}
      <span className="ps-spacer" aria-hidden="true" />
      {picker ? (
        <div className="ps-ppicker" role="group" aria-label={picker.label} {...k("Frame[1]")}>
          <span {...keyOf(picker.bill)}>{picker.bill.text}</span>
          <IconChevronDown size={12} {...k("Frame[1]/Icon/chevron-down[0]")} />
        </div>
      ) : null}
      {search ? (
        <button type="button" className="ps-psearch" aria-label={search.label} aria-expanded={search.expanded} aria-controls={search.controls} onClick={search.onOpen}>
          <IconSearch size={20} {...k("Icon/search[0]")} />
        </button>
      ) : null}
    </header>
  );
}

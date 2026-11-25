// The theme choice for every page (team lead 2026-11-25: the workbench only followed the system setting, so a Mac in dark mode never
// showed the light theme): Light, Dark or System, remembered in this browser only (localStorage, read with care since storage can be
// blocked), and applied as data-theme on the root; System removes it so tokens.css follows prefers-color-scheme. The lead made it.

export type ThemeChoice = "light" | "dark" | "system";
const KEY = "b2p-theme";

export function themeChoice(): ThemeChoice {
  try {
    const v = localStorage.getItem(KEY);
    return v === "light" || v === "dark" ? v : "system";
  } catch {
    return "system";
  }
}

function apply(choice: ThemeChoice): void {
  const root = document.documentElement;
  if (choice === "system") root.removeAttribute("data-theme");
  else root.setAttribute("data-theme", choice);
}

export function setThemeChoice(choice: ThemeChoice): void {
  try {
    if (choice === "system") localStorage.removeItem(KEY);
    else localStorage.setItem(KEY, choice);
  } catch {
    // storage blocked: the choice holds for this page only
  }
  apply(choice);
}

/** Apply the remembered choice (called once at start, before the first render). */
export function applyStoredTheme(): void {
  apply(themeChoice());
}


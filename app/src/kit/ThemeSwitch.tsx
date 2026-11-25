// The Light, Dark, System switch of the workbench top bar (team lead 2026-11-25), kept apart from theme.ts so the public first route
// carries only the small theme functions. The lead made it.
import { useState } from "react";
import { setThemeChoice, themeChoice, type ThemeChoice } from "./theme";

const OPTIONS: Array<[ThemeChoice, string]> = [
  ["light", "Light"],
  ["dark", "Dark"],
  ["system", "System"],
];

/** A three-way switch: Light, Dark, System (pressed buttons in a labelled group). */
export function ThemeSwitch(): React.JSX.Element {
  const [choice, setChoice] = useState<ThemeChoice>(themeChoice);
  return (
    <span className="theme-switch" role="group" aria-label="Theme">
      {OPTIONS.map(([v, label]) => (
        <button
          key={v}
          type="button"
          aria-pressed={choice === v}
          className={choice === v ? "on" : undefined}
          onClick={() => {
            setThemeChoice(v);
            setChoice(v);
          }}
        >
          {label}
        </button>
      ))}
    </span>
  );
}

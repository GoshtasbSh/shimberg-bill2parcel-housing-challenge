// Interactive primitives of the Atlas kit: buttons, selector pills, the segmented control and the theme toggle.
// Session 09; use one primary button per screen. Session F1 (WP2) restyled the Button to the Figma page-04 set: kind primary,
// secondary or ghost (the old "tertiary" variant draws as Ghost) and size l (44 px, default) or m (36 px), plus the figmaKey prop.
import { useState } from "react";
import { fk, type FigmaKeyed } from "./figmaKey";
import { Icon, type IconName } from "./Icons";

type Kind = "primary" | "secondary" | "ghost";
type ButtonProps = React.ButtonHTMLAttributes<HTMLButtonElement> &
  FigmaKeyed & { icon?: IconName; size?: "l" | "m" } & ({ variant: "primary" | "secondary" | "tertiary"; kind?: never } | { kind: Kind; variant?: never });

export function Button({ variant, kind, size = "l", icon, children, className, figmaKey, type = "button", ...rest }: ButtonProps): React.JSX.Element {
  const cls = `btn ${kind ?? variant}${size === "m" ? " m" : ""}${className ? ` ${className}` : ""}`;
  return (
    <button type={type} className={cls} {...fk(figmaKey)} {...rest}>
      {icon ? <Icon name={icon} /> : null}
      {children}
    </button>
  );
}

type SelectorProps = Omit<React.ButtonHTMLAttributes<HTMLButtonElement>, "value"> & {
  icon: IconName;
  label: string;
  value: string;
};

/** A 44 px pill that opens a choice list; the label is spoken, the value is shown. */
export function SelectorPill({ icon, label, value, type = "button", ...rest }: SelectorProps): React.JSX.Element {
  return (
    <button type={type} className="pill" aria-label={`${label}: ${value}`} {...rest}>
      <Icon name={icon} />
      {value}
      <Icon name="chev" />
    </button>
  );
}

type Option = { value: string; label: string };

// V31 WP1: the group carries an accessible name (WCAG 1.3.1, 4.1.2); callers pass what the choice is about.
export function Segmented({ label, options, value, onChange }: { label: string; options: Option[]; value: string; onChange: (v: string) => void }): React.JSX.Element {
  return (
    <div className="seg" role="group" aria-label={label}>
      {options.map((o) => (
        <button key={o.value} type="button" className={o.value === value ? "active" : undefined} aria-pressed={o.value === value} onClick={() => onChange(o.value)}>
          {o.label}
        </button>
      ))}
    </div>
  );
}

function isDark(root: HTMLElement): boolean {
  const set = root.getAttribute("data-theme");
  if (set) return set === "dark";
  return typeof matchMedia === "function" && matchMedia("(prefers-color-scheme: dark)").matches;
}

/** Flips data-theme on the root element between light and dark. */
export function ThemeToggle(): React.JSX.Element {
  const [, bump] = useState(0);
  const flip = (): void => {
    const root = document.documentElement;
    root.setAttribute("data-theme", isDark(root) ? "light" : "dark");
    bump((n) => n + 1);
  };
  return (
    <button type="button" className="iconbtn" aria-label="Toggle light and dark theme" onClick={flip}>
      <Icon name="theme" />
    </button>
  );
}

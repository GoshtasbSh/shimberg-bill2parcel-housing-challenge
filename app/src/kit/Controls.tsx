// Interactive primitives of the Atlas kit: buttons, selector pills, the segmented control and the theme toggle.
// Session 09; use one primary button per screen.
import { useState } from "react";
import { Icon, type IconName } from "./Icons";

type ButtonProps = React.ButtonHTMLAttributes<HTMLButtonElement> & {
  variant: "primary" | "secondary" | "tertiary";
  icon?: IconName;
};

export function Button({ variant, icon, children, className, type = "button", ...rest }: ButtonProps): React.JSX.Element {
  return (
    <button type={type} className={`btn ${variant}${className ? ` ${className}` : ""}`} {...rest}>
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

export function Segmented({ options, value, onChange }: { options: Option[]; value: string; onChange: (v: string) => void }): React.JSX.Element {
  return (
    <div className="seg" role="group">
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

// Frame-level pieces with no page-04 component set: the Card (elevation-1 surface) and the modal Dialog (elevation-3, scrim).
// Session F1 made them (WP2) from the frames that use them; they are pixel-gated in the first frame gate that holds them (F2, F3 or F5).
import { useEffect, useId, useRef } from "react";
import { fk, type FigmaKeyed } from "./figmaKey";

// tabIndex, role and ariaLabel are optional add-ons (Session F2): a scrolling card is a named, focusable region (WCAG 2.1.1).
export function Card({ children, figmaKey, as: Tag = "div", className, tabIndex, role, ariaLabel }: FigmaKeyed & { children: React.ReactNode; as?: "div" | "section" | "article"; className?: string; tabIndex?: number; role?: string; ariaLabel?: string }): React.JSX.Element {
  return <Tag className={className ? `card ${className}` : "card"} tabIndex={tabIndex} role={role} aria-label={ariaLabel} {...fk(figmaKey)}>{children}</Tag>;
}

type DialogProps = FigmaKeyed & { title: string; open: boolean; onClose: () => void; children: React.ReactNode; actions?: React.ReactNode };

/** A modal dialog: focus moves in on open, Escape closes, focus returns to the opener (2.4.3, 2.1.2). */
export function Dialog({ title, open, onClose, children, actions, figmaKey }: DialogProps): React.JSX.Element | null {
  const id = useId();
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const opener = document.activeElement as HTMLElement | null;
    box.current?.focus();
    const onKey = (e: KeyboardEvent): void => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      opener?.focus?.();
    };
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="dialog-scrim">
      <div ref={box} className="dialog" role="dialog" aria-modal="true" aria-labelledby={id} tabIndex={-1} {...fk(figmaKey)}>
        <h2 id={id}>{title}</h2>
        {children}
        {actions ? <div className="dialog-actions">{actions}</div> : null}
      </div>
    </div>
  );
}

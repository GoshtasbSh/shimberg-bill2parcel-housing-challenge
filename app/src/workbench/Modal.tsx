// The workbench modal dialog of W3c, W3d and W3e: a scrim plus a 560 px dialog, aria-modal and labelled by its title, focus moved in on
// open, Tab and Shift+Tab kept inside (focus trap), Escape closes, focus returns to the opener. Session F5 made it (WP2); the F1 kit
// Dialog has no focus trap and its box differs from these frames, and shared kit components stay unchanged.
import { useEffect, useId, useRef } from "react";
import { fk } from "../kit/figmaKey";

const FOCUSABLE = 'a[href], button:not([disabled]), input:not([disabled]), textarea:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])';

type Props = {
  title: string;
  onClose: () => void;
  children: React.ReactNode;
  k: (p?: string) => string | undefined;
  titleKey?: string;
  /** Element id that describes the dialog (aria-describedby), when there is one. */
  describedBy?: string;
  /** The frames draw two scrims: W3c black at 50 % (60 % dark), W3d and W3e bg/inverse at 42 %. */
  scrim?: "black" | "inverse";
  /** An extra class on the dialog box (W3e sits 24 px below the centre in its frame). */
  className?: string;
};

export function Modal({ title, onClose, children, k, titleKey, describedBy, scrim = "inverse", className }: Props): React.JSX.Element {
  const id = useId();
  const box = useRef<HTMLDivElement>(null);
  const close = useRef(onClose);
  close.current = onClose;
  useEffect(() => {
    const opener = document.activeElement as HTMLElement | null;
    box.current?.focus();
    const onKey = (e: KeyboardEvent): void => {
      const el = box.current;
      if (!el) return;
      if (e.key === "Escape") {
        e.preventDefault();
        close.current();
        return;
      }
      if (e.key !== "Tab") return;
      const items = [...el.querySelectorAll<HTMLElement>(FOCUSABLE)].filter((n) => !n.closest("[hidden]"));
      if (!items.length) {
        e.preventDefault();
        return;
      }
      const first = items[0];
      const last = items[items.length - 1];
      const at = document.activeElement;
      if (e.shiftKey && (at === first || at === el || !el.contains(at))) {
        e.preventDefault();
        last.focus();
      } else if (!e.shiftKey && (at === last || !el.contains(at))) {
        e.preventDefault();
        first.focus();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("keydown", onKey);
      if (opener && document.contains(opener)) opener.focus();
    };
  }, []);
  return (
    <div className="wb-modal">
      <div className={`wb-scrim ${scrim}`} aria-hidden="true" {...fk(k("Scrim[0]"))} />
      <div ref={box} className={className ? `wb-dialog ${className}` : "wb-dialog"} role="dialog" aria-modal="true" aria-labelledby={id} aria-describedby={describedBy} tabIndex={-1} {...fk(k("Dialog[0]"))}>
        <h2 id={id} className="wb-dlg-title"><span {...fk(k(titleKey ?? `Dialog[0]/${title}[0]`))}>{title}</span></h2>
        {children}
      </div>
    </div>
  );
}

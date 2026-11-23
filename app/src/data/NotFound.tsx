// The catch-all page (Session F7, F7-9, lead decision 2026-11-22): any path no route registers, including the workbench pages V28b has
// not built yet (W4, W4b, W7, W8), shows this page instead of a blank body. It uses the kit's card and t-* classes like the PageState
// unknown-run card; the h1 and gloss are the vocab entry terms.page_not_found, and the two links above it carry the shell's own labels.
// App.tsx loads it lazily. It imports no module the first route holds alone (not PageState or kit/Card): sharing one made the bundler
// split them out of the entry chunk, +744 B gzip on the first route (checker, 2026-11-22). Its focus effect matches useFocusH1.
import { useLayoutEffect, useRef } from "react";
import { Link, useLocation } from "react-router";
import { VOCAB } from "../api/vocab";

const NOT_FOUND = VOCAB.terms.page_not_found;

/** The shell labels it shows, the same text as content/shell.ts SHELL (routes.test.tsx checks they are equal). They are copied, not
 *  imported: importing content/shell here, or passing SHELL in from App.tsx, made the bundler split chunks out of the first route
 *  (+121 B and +551 B gzip, measured 2026-11-22; this copy adds +34 B). */
export const NOT_FOUND_LABELS = { mainNav: "Main", brand: "Bill2Parcel", how: "How it works" } as const;

export default function NotFound(): React.JSX.Element {
  const labels = NOT_FOUND_LABELS;
  const h1 = useRef<HTMLHeadingElement>(null);
  // Re-run on each path: back or forward between two unknown paths keeps this page mounted (checker LOW, 2026-11-22).
  const { pathname } = useLocation();
  useLayoutEffect(() => h1.current?.focus(), [pathname]);
  return (
    <main id="main" style={{ padding: 24, maxWidth: 720, margin: "0 auto" }} data-page-state="not_found">
      <nav aria-label={labels.mainNav} className="t-body-small" style={{ display: "flex", flexWrap: "wrap", gap: 16, marginBottom: 16 }}>
        <Link to="/">{labels.brand}</Link>
        <Link to="/how-it-works">{labels.how}</Link>
      </nav>
      <section className="card">
        <h1 ref={h1} tabIndex={-1} className="t-heading-h1" style={{ margin: 0, overflowWrap: "anywhere" }}>
          {NOT_FOUND.label}
        </h1>
        <p className="t-body-small" style={{ margin: "12px 0 0", color: "var(--text-secondary)" }}>
          {NOT_FOUND.gloss}
        </p>
      </section>
    </main>
  );
}

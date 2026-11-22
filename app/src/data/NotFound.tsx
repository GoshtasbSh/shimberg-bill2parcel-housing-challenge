// The catch-all page (Session F7, F7-9, lead decision 2026-11-22): any path no route registers, including the workbench pages V28b has
// not built yet (W4, W4b, W7, W8), shows this page instead of a blank body. Built from F1 kit pieces (Card, t-* classes) like the
// PageState unknown-run card; the h1 and gloss are the vocab entry terms.page_not_found, and the two links above it are the shell's own
// labels (content/shell.ts). App.tsx loads it lazily, so the first route "/" ships none of it. useFocusH1 moves focus to its h1.
import { Link } from "react-router";
import { VOCAB } from "../api/vocab";
import { SHELL } from "../content/shell";
import { Card } from "../kit/Card";
import { useFocusH1 } from "./PageState";

const NOT_FOUND = VOCAB.terms.page_not_found;

export default function NotFound(): React.JSX.Element {
  useFocusH1();
  return (
    <main id="main" style={{ padding: 24, maxWidth: 720, margin: "0 auto" }} data-page-state="not_found">
      <nav aria-label={SHELL.mainNav} className="t-body-small" style={{ display: "flex", flexWrap: "wrap", gap: 16, marginBottom: 16 }}>
        <Link to="/">{SHELL.brand}</Link>
        <Link to="/how-it-works">{SHELL.nav.how}</Link>
      </nav>
      <Card as="section">
        <h1 className="t-heading-h1" style={{ margin: 0, overflowWrap: "anywhere" }}>
          {NOT_FOUND.label}
        </h1>
        <p className="t-body-small" style={{ margin: "12px 0 0", color: "var(--text-secondary)" }}>
          {NOT_FOUND.gloss}
        </p>
      </Card>
    </main>
  );
}

// The "No UF account?" card (D-4.11 free path): says that only drafting rules from bill text needs UF NaviGator, and links to the
// docs for writing a rules file by hand, which the same review gate and run accept with no language model.
// Session V09 made it (WP3) from F1 tokens and kit components only (Card, the t-* type classes); it has no Figma frame yet.
import { Card } from "./Card";

/** The hand-written rules guide in the repo docs; a page that hosts the docs elsewhere passes its own docsHref. */
export const HAND_WRITTEN_DOCS =
  "https://github.com/GoshtasbSh/shimberg-bill2parcel-housing-challenge/blob/main/docs/hand-written-rules.md";

export function NoUfAccountCard({ docsHref = HAND_WRITTEN_DOCS }: { docsHref?: string }): React.JSX.Element {
  return (
    <Card as="section">
      <h2 className="t-heading-h3" style={{ margin: "0 0 8px" }}>
        No UF account?
      </h2>
      <p className="t-body-small" style={{ margin: 0, color: "var(--text-primary)" }}>
        Drafting rules from bill text uses UF NaviGator and needs a UF account. Everything else, including a new bill written by hand,
        runs without it. Each rule still needs a named reviewer before a run.
      </p>
      <p className="t-body-small" style={{ margin: "12px 0 0" }}>
        <a href={docsHref} style={{ color: "var(--accent-text)" }}>
          Write rules by hand
        </a>
      </p>
    </Card>
  );
}

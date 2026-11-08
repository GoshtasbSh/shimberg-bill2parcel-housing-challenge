// The refusal page (ARCH-17, D-3.5): shown instead of any number when a run's answers file or Figure fails the runtime validator.
// Session V09 made it (WP2) from F1 tokens and kit components only (Card, Callout, the t-* type classes); it has no Figma frame.
// It names the run_hash (and the schema_version when the file states one) so a person can report which run was refused.
import { useEffect, useRef } from "react";
import { Card } from "../kit/Card";
import { Callout } from "../kit/Panel";

export const REFUSAL_TITLE = "This run's data does not match this app version";

const page: React.CSSProperties = { padding: "24px 16px", maxWidth: 720, margin: "0 auto", color: "var(--text-primary)" };
const wrap: React.CSSProperties = { overflowWrap: "anywhere", wordBreak: "break-all" };

export type RefusalPageProps = { run_hash: string | null; schema_version: string | null };

export function RefusalPage({ run_hash, schema_version }: RefusalPageProps): React.JSX.Element {
  const h1 = useRef<HTMLHeadingElement>(null);
  useEffect(() => h1.current?.focus(), []);
  return (
    <main style={page} aria-labelledby="refusal-title">
      <Card as="section">
        <div role="alert">
          <h1 id="refusal-title" ref={h1} tabIndex={-1} className="t-heading-h1" style={{ marginBottom: 12, outline: "none" }}>
            {REFUSAL_TITLE}
          </h1>
        </div>
        <Callout tone="bad" title="No numbers are shown from this run">
          <p className="t-body-small" style={{ margin: "4px 0 0" }}>
            The file failed this app's checks, so the app shows none of it rather than part of it. Open a run made for this app version, or
            rebuild this run.
          </p>
        </Callout>
        <dl style={{ margin: "16px 0 0", display: "grid", gap: 4 }}>
          <dt className="t-label-caption" style={{ color: "var(--text-secondary)" }}>
            Run
          </dt>
          <dd className="t-mono-small" style={{ margin: 0, ...wrap }}>
            {run_hash ?? "unknown"}
          </dd>
          {schema_version ? (
            <>
              <dt className="t-label-caption" style={{ color: "var(--text-secondary)", marginTop: 8 }}>
                Schema version
              </dt>
              <dd className="t-mono-small" style={{ margin: 0 }}>
                {schema_version}
              </dd>
            </>
          ) : null}
        </dl>
      </Card>
    </main>
  );
}
